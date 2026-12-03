"""Build the edit list that normalizes dcterms:extent and fixes dcterms:format.

Canonical extent: "W × H px" for rasters, "W × H mm" for PDFs (page 1).
Placeholder media may hold two px sizes joined by " / ". Data files get none.

Rules:
    placeholder: never download. "tbd" -> remove the field. Else reformat as px.
    PDF: measure page 1 of the file in mm. Note pages that differ.
    raster: keep the old size when the format matches the file and the text
        parses as px. Else download and measure with Pillow. Fix a wrong format.
    data file: set a missing dcterms:format from the file name. Add no extent.

Read-only. Downloads files into backups/extent_<time>/ and checks the sha256.
Writes the edits JSON for scripts/fix_dsp_readiness.py --edits and a CSV with
the same stem. Exit code 1 when a record cannot be handled.

Usage:
    uv run --locked --with pypdf --with pillow \\
        python scripts/build_extent_edits.py extent_edits.json
"""

import csv
import hashlib
import json
import os
import re
import sys
import urllib.request
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sgb_validator.api import Omeka  # noqa: E402
from sgb_validator.snapshots import capture_snapshot  # noqa: E402
from sgb_validator.transformations import (  # noqa: E402
    format_extent,
    has_placeholder_media,
    normalize_whitespace,
)

KEYS = ("type", "@value", "@id", "o:label")
MM_TOLERANCE = 0.5
NUMBER = r"\d+(?:['’]\d{3})*(?:\.\d+)?"
SIZE = rf"({NUMBER})\s*[x×]\s*({NUMBER})\s*(px|mm)?"
EXTENT = re.compile(rf"{SIZE}(?:\s*/\s*{SIZE})?", re.IGNORECASE)
#: Left-to-right and right-to-left marks and the four isolates.
INVISIBLE = re.compile(
    "[\N{LEFT-TO-RIGHT MARK}\N{RIGHT-TO-LEFT MARK}\N{LEFT-TO-RIGHT ISOLATE}"
    "\N{RIGHT-TO-LEFT ISOLATE}\N{FIRST STRONG ISOLATE}\N{POP DIRECTIONAL ISOLATE}]"
)
DATA_FORMATS = {".csv": "text/csv", ".geojson": "application/geo+json"}
GEOJSON_TYPES = {"FeatureCollection", "Feature"}
PDF = "application/pdf"
#: PDFs whose figure is not on page 1: one 12-page PDF that holds two figures.
FIGURE_PAGE = {12277: 8, 12301: 7}


def shape(value: dict[str, Any]) -> dict[str, Any]:
    return {k: value[k] for k in KEYS if value.get(k) not in (None, "")}


def edit(
    record: dict[str, Any], field: str, new: list[dict[str, Any]], why: str
) -> dict[str, Any]:
    return {
        "kind": "media",
        "id": record["o:id"],
        "field": field,
        "old": [shape(v) for v in record.get(field) or []],
        "new": new,
        "why": why,
    }


def parse_extent(text: str) -> list[tuple[float, float, str | None]] | None:
    """One or two sizes (width, height, unit or None). None when text is no size."""
    match = EXTENT.fullmatch(normalize_whitespace(INVISIBLE.sub("", text)))
    if not match:
        return None
    parts = match.groups()
    sizes = []
    for i in range(0, 6, 3):
        if parts[i] is not None:
            w, h = (
                float(p.replace("'", "").replace("’", "")) for p in parts[i : i + 2]
            )
            unit = parts[i + 2].lower() if parts[i + 2] else None
            sizes.append((w, h, unit))
    return sizes


class Tools(NamedTuple):
    """The functions that read files. Tests replace them."""

    pdf: Callable[[dict[str, Any]], tuple[float, float, bool]]  # mm, pages differ
    raster: Callable[[dict[str, Any]], tuple[int, int, str | None]]  # px, MIME type
    json_type: Callable[[dict[str, Any]], Any]


def text_of(values: list[dict[str, Any]]) -> str:
    return " | ".join(str(v.get("@value") or v.get("@id") or "") for v in values)


def plan_media(
    record: dict[str, Any], tools: Tools
) -> tuple[list[dict[str, Any]], list[str]]:
    """Rows for one media record: edit (or None), field, rule, note. And errors."""
    rows: list[dict[str, Any]] = []
    media_type = record.get("o:media_type")
    formats = record.get("dcterms:format") or []
    extents = record.get("dcterms:extent") or []
    old_text = text_of(extents)

    def row(field: str, rule: str, new_text: str | None, note: str = "") -> None:
        old_values = record.get(field) or []
        if field == "dcterms:format":
            like = old_values[0] if old_values else {"type": "customvocab:15"}
            new = [{**shape(like), "@value": new_text}]
            if not old_values:
                # Omeka gives a new format value @language "en", like all others.
                # A replaced value keeps the language of the old value.
                new[0]["@language"] = "en"
            why = "format matches file (issue 69)"
        else:
            like = old_values[0] if old_values else {"type": "literal"}
            new = [{**shape(like), "@value": new_text}] if new_text else []
            why = "normalize extent (issue 69)"
        changed = text_of(old_values) != (new_text or "")
        rows.append(
            {
                "field": field,
                "old": text_of(old_values),
                "new": new_text or "",
                "rule": rule,
                "note": note,
                "edit": edit(record, field, new, why) if changed else None,
            }
        )

    if len(extents) > 1 or len(formats) > 1:
        return [], ["more than one extent or format value"]
    if has_placeholder_media(record):
        if not extents:
            return [], []
        if old_text.strip().lower() == "tbd":
            row("dcterms:extent", "placeholder tbd removed", None)
            return rows, []
        sizes = parse_extent(old_text)
        if not sizes or any(unit not in (None, "px") for *_, unit in sizes):
            return [], [f"placeholder extent {old_text!r} cannot be parsed as px"]
        new = " / ".join(format_extent(w, h, "px") for w, h, _ in sizes)
        row("dcterms:extent", "placeholder reformatted", new)
        return rows, []
    if media_type == PDF:
        width, height, differ = tools.pdf(record)
        note = "pages differ" if differ else ""
        sizes = parse_extent(old_text) if extents else None
        if sizes and len(sizes) == 1 and sizes[0][2] == "mm":
            diff = max(abs(sizes[0][0] - width), abs(sizes[0][1] - height))
            if diff > MM_TOLERANCE:
                was = f"was {old_text}, diff {diff:.2f}"
                note = "; ".join(filter(None, [note, was]))
        if not formats or formats[0].get("@value") != PDF:
            row("dcterms:format", "format fixed", PDF)
        rule = "pdf measured" if extents else "pdf extent added"
        row("dcterms:extent", rule, format_extent(width, height, "mm"), note)
        return rows, []
    if isinstance(media_type, str) and media_type.startswith("image/"):
        old_format = formats[0].get("@value") if formats else None
        sizes = parse_extent(old_text) if extents else None
        usable = (
            old_format == media_type
            and sizes is not None
            and len(sizes) == 1
            and sizes[0][2] in (None, "px")
            and sizes[0][0] > 0
            and sizes[0][1] > 0
        )
        if usable and sizes:
            new = format_extent(sizes[0][0], sizes[0][1], "px")
            row("dcterms:extent", "raster reformatted", new)
            return rows, []
        width, height, found = tools.raster(record)
        if found != media_type:
            return [], [f"o:media_type {media_type} but Pillow reads {found}"]
        if old_format != media_type:
            row("dcterms:format", "format fixed", media_type)
        row("dcterms:extent", "raster measured", format_extent(width, height, "px"))
        return rows, []
    source = str(record.get("o:source") or "")
    if not formats:
        suffix = Path(source).suffix.lower()
        if suffix == ".json":
            suffix = ".geojson"
        new_format = DATA_FORMATS.get(suffix)
        if not new_format:
            return [], [f"no format for data file {source!r}"]
        if new_format == "application/geo+json" and (
            tools.json_type(record) not in GEOJSON_TYPES
        ):
            return [], [f"{source} is JSON but not GeoJSON"]
        row("dcterms:format", "data format added", new_format)
    if extents:
        rows.append(
            {
                "field": "dcterms:extent",
                "old": old_text,
                "new": old_text,
                "rule": "data file has extent",
                "note": "left alone",
                "edit": None,
            }
        )
    return rows, []


class Downloader:
    """Download a media file once. Check the sha256. Reuse a good earlier copy."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.folder = base / f"extent_{datetime.now():%Y%m%d_%H%M%S}"

    def path(self, record: dict[str, Any]) -> Path:
        name = f"{record['o:id']}_{Path(str(record.get('o:source'))).name}"
        wanted = record["o:sha256"]
        for old in sorted(self.base.glob(f"extent_*/{name}")):
            if hashlib.sha256(old.read_bytes()).hexdigest() == wanted:
                return old
        if not self.folder.exists():
            self.folder.mkdir(parents=True, mode=0o700)
        target = self.folder / name
        print(f"  download {name}", flush=True)
        urllib.request.urlretrieve(record["o:original_url"], target)
        if hashlib.sha256(target.read_bytes()).hexdigest() != wanted:
            target.unlink()
            raise RuntimeError(f"media/{record['o:id']}: downloaded file differs")
        return target

    def pdf(self, record: dict[str, Any]) -> tuple[float, float, bool]:
        from pypdf import PdfReader

        def mm(page: Any) -> tuple[float, float]:
            w, h = (float(page.mediabox.width), float(page.mediabox.height))
            if page.rotation % 180:
                w, h = h, w
            return w * 25.4 / 72, h * 25.4 / 72

        pages = PdfReader(self.path(record)).pages
        width, height = mm(pages[FIGURE_PAGE.get(record["o:id"], 1) - 1])
        differ = any(
            max(abs(w - width), abs(h - height)) > MM_TOLERANCE
            for w, h in map(mm, pages[1:])
        )
        return width, height, differ

    def raster(self, record: dict[str, Any]) -> tuple[int, int, str | None]:
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = None
        with Image.open(self.path(record)) as image:
            return image.width, image.height, Image.MIME.get(image.format or "")

    def json_type(self, record: dict[str, Any]) -> Any:
        data = json.loads(self.path(record).read_text())
        return data.get("type") if isinstance(data, dict) else None


def build(
    media: list[dict[str, Any]], tools: Tools
) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str]]:
    """Edits, CSV rows and errors for all media."""
    edits: list[dict[str, Any]] = []
    table: list[dict[str, str]] = []
    errors: list[str] = []
    for number, record in enumerate(media, start=1):
        try:
            rows, problems = plan_media(record, tools)
        except Exception as exc:  # one bad file must not stop the rest
            rows, problems = [], [f"{type(exc).__name__}: {exc}"]
        errors += [f"media/{record['o:id']}: {p}" for p in problems]
        identifier = text_of(record.get("dcterms:identifier") or [])
        for r in rows:
            if r["edit"]:
                edits.append(r["edit"])
            if r["edit"] or r["note"]:
                keys = ("field", "old", "new", "rule", "note")
                table.append(
                    {"id": str(record["o:id"]), "identifier": identifier}
                    | {k: r[k] for k in keys}
                )
        for p in problems:
            table.append(
                {"id": str(record["o:id"]), "identifier": identifier}
                | {"field": "", "old": "", "new": "", "rule": "error", "note": p}
            )
        if number % 500 == 0:
            print(f"{number} of {len(media)} media planned", flush=True)
    return edits, table, errors


def main() -> int:
    out = Path(sys.argv[1])
    load_dotenv(ROOT / ".env")
    with Omeka(
        os.environ["OMEKA_URL"],
        os.environ["KEY_IDENTITY"],
        os.environ["KEY_CREDENTIAL"],
    ) as api:
        snapshot = capture_snapshot(api, int(os.environ.get("ITEM_SET_ID", "10780")))
    loader = Downloader(ROOT / "backups")
    tools = Tools(loader.pdf, loader.raster, loader.json_type)
    edits, table, errors = build(snapshot.media, tools)
    out.write_text(json.dumps({"edits": edits}, ensure_ascii=False, indent=2) + "\n")
    with out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, ["id", "identifier", "field", "old", "new", "rule", "note"]
        )
        writer.writeheader()
        writer.writerows(table)
    counts = Counter((e["field"], e["why"]) for e in edits)
    print(f"{len(edits)} edits ({dict(counts)}) -> {out}")
    for error in errors:
        print(f"ERROR {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
