"""Merge the nine legacy items of issue 69 (task E3) into their twins.

Rules (decided 2026-12-02):
    keep the highest resolution file of each view, preferably TIFF
    keep every distinct view or data file
    delete a legacy item only when its twin holds all of its content

Each step of PLAN uses a file of a legacy media:
    replace: the legacy file is a better version of a twin media. A new media
        takes the metadata, identifier and position of the twin media. The old
        twin media is deleted.
    add: the legacy file is a view or data file that the twin lacks. A new
        media gets the metadata of a twin media, with its own identifier,
        title and description.
After the steps, the legacy items (with their media) are deleted.

Preview by default. It downloads every file that a step uses or a delete
removes into the backup folder and checks its SHA-256.
--apply --exclusive-write writes. Every created media is read back with its
file size and SHA-256. Every delete is checked with a 404.

Usage:
    uv run python scripts/merge_legacy_items.py
    uv run python scripts/merge_legacy_items.py --apply --exclusive-write
"""

import argparse
import hashlib
import json
import os
import struct
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sgb_validator.api import Omeka, OmekaClient, optional_get  # noqa: E402
from sgb_validator.changes import ref_id, writable  # noqa: E402
from sgb_validator.transformations import format_extent  # noqa: E402
from sgb_validator.writes import (  # noqa: E402
    create_record,
    require_exclusive_write,
    update_record,
)

ITEM_SET = 10780
TEXT = "literal"

#: legacy item -> twin item, with the steps that move legacy files.
PLAN: list[dict[str, Any]] = [
    {"legacy": 10334, "twin": 10796, "replace": [{"old": 10797, "file": 10622}]},
    {
        "legacy": 10353,
        "twin": 10881,
        "add": [
            {
                "file": 10699,
                "like": 10882,
                "identifier": "m24030_2",
                "title": "Die ‹Grosse Gelte› der Weinleutenzunft (Ansicht von oben)",
            }
        ],
    },
    {
        "legacy": 10355,
        "twin": 10885,
        "add": [
            {
                "file": 10716,
                "like": 10913,
                "identifier": "m13184_4",
                "title": "Geodaten: Distanzen von Basel",
                "description": "Distanzzonen von 25 km um Basel.\n"
                "Koordinatensystem: EPSG:2056 - CH1903+ / LV95",
            }
        ],
    },
    {"legacy": 10375, "twin": 10929},
    {"legacy": 10377, "twin": 10933, "replace": [{"old": 10934, "file": 10598}]},
    {"legacy": 10442, "twin": 11428},
    {"legacy": 10443, "twin": 11430},
    {
        "legacy": 10444,
        "twin": 11432,
        "add": [
            {
                "file": 10691,
                "like": 11433,
                "identifier": "m23700_2",
                "title": "Chronometer (Zifferblatt)",
            }
        ],
    },
]


def image_size(path: Path) -> str | None:
    """The extent "W × H px" of a JPEG or TIFF file, or None."""
    data = path.read_bytes()
    if data[:2] == b"\xff\xd8":
        i = 2
        while i < len(data) - 9:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                height, width = struct.unpack(">HH", data[i + 5 : i + 9])
                return format_extent(width, height, "px")
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            i += 2 + struct.unpack(">H", data[i + 2 : i + 4])[0]
    if data[:2] in (b"II", b"MM"):
        order = "<" if data[:2] == b"II" else ">"
        offset = struct.unpack(order + "I", data[4:8])[0]
        count = struct.unpack(order + "H", data[offset : offset + 2])[0]
        size: dict[int, int] = {}
        for k in range(count):
            entry = data[offset + 2 + 12 * k : offset + 14 + 12 * k]
            tag, kind = struct.unpack(order + "HH", entry[:4])
            if tag in (256, 257):
                fmt = order + ("H" if kind == 3 else "I")
                size[tag] = struct.unpack(fmt, entry[8 : 8 + struct.calcsize(fmt)])[0]
        if 256 in size and 257 in size:
            return format_extent(size[256], size[257], "px")
    return None


def set_literal(record: dict[str, Any], field: str, value: str) -> None:
    """Replace the first value of a field, keep its shape."""
    values = record.get(field) or []
    if values:
        record[field] = [{**values[0], "@value": value}]


def media_payload(
    like: dict[str, Any],
    *,
    source: str,
    identifier: str,
    media_type: str | None,
    extent: str | None,
    title: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """Omeka JSON for a new media that copies the metadata of another media."""
    data = writable("media", like)
    for key in ("o:item", "o:media", "o:item_set", "o:site", "o:thumbnail"):
        data.pop(key, None)
    data.update({"o:ingester": "upload", "o:source": source})
    set_literal(data, "dcterms:identifier", identifier)
    if title:
        set_literal(data, "dcterms:title", title)
    if description:
        set_literal(data, "dcterms:description", description)
    if media_type and media_type.startswith("image/"):
        set_literal(data, "dcterms:format", media_type)
    if extent:
        set_literal(data, "dcterms:extent", extent)
    elif not str(media_type).startswith("image/"):
        data.pop("dcterms:extent", None)
    return data


def download(record: dict[str, Any], folder: Path) -> Path:
    """Save the original file of a media and check its SHA-256."""
    path = folder / f"{record['o:id']}_{Path(record['o:source'].strip()).name}"
    if not path.exists():
        urllib.request.urlretrieve(record["o:original_url"], path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != record["o:sha256"]:
        raise RuntimeError(f"media/{record['o:id']}: downloaded file differs")
    return path


def put_media(api: OmekaClient, item_id: int, order: list[int], folder: Path) -> None:
    """Set the media order of an item. Live media not in order go last."""
    item = api.get("items", item_id)
    live = [ref_id(r) for r in item.get("o:media", [])]
    order = [rid for rid in order if rid in live]
    order += [rid for rid in live if rid not in order]
    update_record(
        api,
        "items",
        item,
        {**item, "o:media": [{"o:id": rid} for rid in order]},
        apply=True,
        backup_dir=folder,
        skip_recent_hours=0,
        exclusive_write=True,
    )


def check_pair(api: OmekaClient, step: dict[str, Any]) -> tuple[dict, dict]:
    legacy, twin = api.get("items", step["legacy"]), api.get("items", step["twin"])
    if legacy["o:is_public"] or legacy.get("o:item_set"):
        raise RuntimeError(f"items/{legacy['o:id']} is public or in a set")
    if ITEM_SET not in {ref_id(r) for r in twin.get("o:item_set", [])}:
        raise RuntimeError(f"items/{twin['o:id']} is not in set {ITEM_SET}")
    return legacy, twin


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--exclusive-write", action="store_true")
    parser.add_argument("--backup-dir", type=Path, default=ROOT / "backups")
    args = parser.parse_args()
    require_exclusive_write(args.apply, args.exclusive_write)
    load_dotenv(ROOT / ".env")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = args.backup_dir / f"legacy_merge_{stamp}"
    folder.mkdir(parents=True, mode=0o700)
    with Omeka(
        os.environ["OMEKA_URL"],
        os.environ["KEY_IDENTITY"],
        os.environ["KEY_CREDENTIAL"],
    ) as api:
        saved: dict[str, Any] = {"items": {}, "media": {}}
        work = []
        for step in PLAN:
            legacy, twin = check_pair(api, step)
            saved["items"][legacy["o:id"]] = legacy
            saved["items"][twin["o:id"]] = twin
            twin_media = [ref_id(r) for r in twin.get("o:media", [])]
            for ref in legacy.get("o:media", []):
                media = api.get("media", ref_id(ref))
                saved["media"][media["o:id"]] = media
                download(media, folder)
            for move in step.get("replace", []):
                if move["old"] not in twin_media:
                    raise RuntimeError(f"media/{move['old']} is not on the twin")
                old = api.get("media", move["old"])
                saved["media"][old["o:id"]] = old
                download(old, folder)
                work.append(("replace", step, move, old))
            for move in step.get("add", []):
                if move["like"] not in twin_media:
                    raise RuntimeError(f"media/{move['like']} is not on the twin")
                work.append(("add", step, move, api.get("media", move["like"])))
        (folder / "records.json").write_text(
            json.dumps(saved, ensure_ascii=False, indent=2) + "\n"
        )
        print(f"Backup: {folder}")
        for action, step, move, base in work:
            source = saved["media"][move["file"]]
            path = download(source, folder)
            final = (
                base["dcterms:identifier"][0]["@value"]
                if action == "replace"
                else move["identifier"]
            )
            payload = media_payload(
                base,
                source=source["o:source"].strip(),
                identifier=f"{final}-neu" if action == "replace" else final,
                media_type=source.get("o:media_type"),
                extent=image_size(path),
                title=move.get("title"),
                description=move.get("description"),
            )
            title = payload["dcterms:title"][0]["@value"]
            print(
                f"{action} items/{step['twin']}: {path.name} as {final} "
                f"({payload.get('dcterms:extent', [{}])[0].get('@value', '-')}) "
                f"«{title}»"
                + (f", then delete media/{base['o:id']}" if action == "replace" else "")
            )
            if not args.apply:
                create_record(api, "media", payload, target_id=step["twin"], file=path)
                continue
            created = create_record(
                api, "media", payload, target_id=step["twin"], file=path, apply=True
            )
            print(f"  created and verified media/{created['o:id']}")
            if action == "add":
                order = [ref_id(r) for r in saved["items"][step["twin"]]["o:media"]]
                put_media(api, step["twin"], order + [created["o:id"]], folder)
            if action == "replace":
                api.delete("media", base["o:id"])
                if optional_get(api, "media", base["o:id"]) is not None:
                    raise RuntimeError(f"media/{base['o:id']} still exists")
                after = {**writable("media", created)}
                set_literal(after, "dcterms:identifier", final)
                update_record(
                    api,
                    "media",
                    created,
                    after,
                    apply=True,
                    backup_dir=folder,
                    skip_recent_hours=0,
                    exclusive_write=True,
                )
                order = [ref_id(r) for r in saved["items"][step["twin"]]["o:media"]]
                order = [created["o:id"] if r == base["o:id"] else r for r in order]
                put_media(api, step["twin"], order, folder)
                new_id = created["o:id"]
                print(f"  deleted media/{base['o:id']}, media/{new_id} is {final}")
        for step in PLAN:
            print(f"delete items/{step['legacy']} (private, not in a set)")
            if args.apply:
                api.delete("items", step["legacy"])
                if optional_get(api, "items", step["legacy"]) is not None:
                    raise RuntimeError(f"items/{step['legacy']} still exists")
                print("  deleted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
