"""Build the follow-up edit list for issue 69.

Rules:
    isPartOf that links an emono volume page -> the DOI link of that volume,
        with the volume title that the DOI already carries in the item set
    media whose rights text names CC BY-SA 4.0 but whose license is CC BY 4.0
        -> the CC BY-SA 4.0 license (the rights text wins, see issue 44)
    media with more than one era -> the one era of its parent item
    item language that is not a language code -> the one language of its media

Read-only. Writes one JSON file for scripts/fix_dsp_readiness.py --edits.
That script previews the edits and applies them. It skips a record whose live
values differ from "old".

Usage:
    uv run python scripts/build_issue69_followup_edits.py issue69_followup.json
"""

import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sgb_validator.api import Omeka  # noqa: E402
from sgb_validator.snapshots import capture_snapshot  # noqa: E402
from sgb_validator.vocabularies import VocabularyLoader  # noqa: E402

#: Volume number -> DOI link of the volume.
VOLUME_DOIS = {
    1: "https://doi.org/10.21255/sgb-01-406352",
    2: "https://doi.org/10.21255/sgb-02-404936",
    3: "https://doi.org/10.21255/sgb-03-345800",
    4: "https://doi.org/10.21255/sgb-04-283636",
    5: "https://doi.org/10.21255/sgb-05-155353",
    6: "https://doi.org/10.21255/sgb-06-810743",
    7: "https://doi.org/10.21255/sgb-07-663402",
    8: "https://doi.org/10.21255/sgb-08-796384",
    9: "https://doi.org/10.21255/sgb-09-486500",
}
EMONO = re.compile(
    r"^https?://emono\.unibas\.ch/stadtgeschichtebasel/catalog/book/band(\d+)/?$"
)
BY = "https://creativecommons.org/licenses/by/4.0/"
BY_SA = "https://creativecommons.org/licenses/by-sa/4.0/"
KEYS = ("type", "@value", "@id", "o:label")


def shape(value: dict[str, Any]) -> dict[str, Any]:
    return {k: value[k] for k in KEYS if value.get(k) not in (None, "")}


def edit(
    kind: str, record: dict[str, Any], field: str, new: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "kind": kind,
        "id": record["o:id"],
        "field": field,
        "old": [shape(v) for v in record.get(field) or []],
        "new": new,
        "why": "issue 69 follow-up",
    }


def volume_titles(items: list[dict[str, Any]]) -> dict[str, str]:
    """The most common o:label of each volume DOI in the item set."""
    labels: dict[str, Counter[str]] = {}
    for item in items:
        for value in item.get("dcterms:isPartOf") or []:
            uri, label = value.get("@id"), value.get("o:label")
            if uri in VOLUME_DOIS.values() and label:
                labels.setdefault(uri, Counter())[label] += 1
    return {uri: counts.most_common(1)[0][0] for uri, counts in labels.items()}


def build_edits(
    items: list[dict[str, Any]], media: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    titles = volume_titles(items)
    valid_language = VocabularyLoader().is_valid_language
    children: dict[int, list[dict[str, Any]]] = {}
    for record in media:
        parent = (record.get("o:item") or {}).get("o:id")
        if isinstance(parent, int):
            children.setdefault(parent, []).append(record)
    eras = {
        item["o:id"]: values[0].get("@value")
        for item in items
        if len(values := item.get("dcterms:temporal") or []) == 1
    }
    edits = []
    for item in items:
        values = item.get("dcterms:isPartOf") or []
        match = EMONO.match(values[0].get("@id") or "") if len(values) == 1 else None
        if match and int(match.group(1)) in VOLUME_DOIS:
            doi = VOLUME_DOIS[int(match.group(1))]
            label = titles.get(doi) or values[0].get("o:label")
            new = [{"type": "uri", "@id": doi, **({"o:label": label} if label else {})}]
            edits.append(edit("items", item, "dcterms:isPartOf", new))
        languages = item.get("dcterms:language") or []
        code = languages[0].get("@value") if len(languages) == 1 else None
        found = {
            v.get("@value")
            for child in children.get(item["o:id"], [])
            for v in child.get("dcterms:language") or []
        }
        if isinstance(code, str) and not valid_language(code) and len(found) == 1:
            [new_code] = found
            if isinstance(new_code, str) and valid_language(new_code):
                new = [{**shape(languages[0]), "@value": new_code}]
                edits.append(edit("items", item, "dcterms:language", new))
    for record in media:
        temporal = record.get("dcterms:temporal") or []
        era = eras.get((record.get("o:item") or {}).get("o:id"))
        if (
            len(temporal) > 1
            and isinstance(era, str)
            and era
            and era in {v.get("@value") for v in temporal}
        ):
            keep = next(v for v in temporal if v.get("@value") == era)
            new = {**shape(keep)}
            if isinstance(keep.get("is_public"), bool):
                new["is_public"] = keep["is_public"]
            edits.append(edit("media", record, "dcterms:temporal", [new]))
        rights = [v.get("@value") or "" for v in record.get("dcterms:rights") or []]
        licenses = record.get("dcterms:license") or []
        if (
            len(licenses) == 1
            and licenses[0].get("@value") == BY
            and any("CC BY-SA 4.0" in text for text in rights)
        ):
            new = [{**shape(licenses[0]), "@value": BY_SA}]
            edits.append(edit("media", record, "dcterms:license", new))
    return edits


def main() -> int:
    out = Path(sys.argv[1])
    load_dotenv(ROOT / ".env")
    with Omeka(
        os.environ["OMEKA_URL"],
        os.environ["KEY_IDENTITY"],
        os.environ["KEY_CREDENTIAL"],
    ) as api:
        snapshot = capture_snapshot(api, int(os.environ.get("ITEM_SET_ID", "10780")))
    edits = build_edits(snapshot.items, snapshot.media)
    out.write_text(json.dumps({"edits": edits}, ensure_ascii=False, indent=2) + "\n")
    counts = Counter((e["kind"], e["field"]) for e in edits)
    print(f"{len(edits)} edits ({dict(counts)}) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
