"""Build the edit list for the 60 items added in issue 69.

Rules:
    isPartOf written as a citation -> the volume DOI link, with the volume title
    one era per item: 12520 -> 20. Jahrhundert, 13204 -> Mittelalter
    media with rights "Bilddaten gemeinfrei" and no license -> Public Domain Mark

Read-only. Writes one JSON file for scripts/fix_dsp_readiness.py --edits.
That script previews the edits and applies them. It skips a record whose live
values differ from "old".

Usage:
    uv run python scripts/build_issue69_edits.py issue69_edits.json
"""

import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sgb_validator.api import Omeka  # noqa: E402
from sgb_validator.snapshots import capture_snapshot  # noqa: E402

#: Start of the written citation -> (volume DOI link, volume title).
VOLUMES = {
    "Baur, Esther/Gafner, Lina (Hg.): Stadträume.": (
        "https://doi.org/10.21255/sgb-09-486500",
        "Stadträume. Offen und begrenzt, gestaltet und umkämpft",
    ),
    "Burghartz, Susanna (Hg.): Aufbrüche, Krisen,": (
        "https://doi.org/10.21255/sgb-04-283636",
        "Aufbrüche, Krisen, Transformationen. 1510 – 1790",
    ),
    "Burkart, Lucas (Hg.): Stadt in Verhandlung.": (
        "https://doi.org/10.21255/sgb-03-345800",
        "Stadt in Verhandlung. 1250 – 1530",
    ),
}
#: Items that need one era. The value comes from the volume.
ERAS = {12520: "20. Jahrhundert", 13204: "Mittelalter"}
PDM = "https://creativecommons.org/publicdomain/mark/1.0/"
KEYS = ("type", "@value", "@id", "o:label")


def shape(value: dict[str, Any]) -> dict[str, Any]:
    return {k: value[k] for k in KEYS if value.get(k) not in (None, "")}


def edit(
    kind: str, record: dict[str, Any], field: str, new: list[dict[str, Any]], why: str
) -> dict[str, Any]:
    return {
        "kind": kind,
        "id": record["o:id"],
        "field": field,
        "old": [shape(v) for v in record.get(field) or []],
        "new": new,
        "why": why,
    }


def build_edits(
    items: list[dict[str, Any]], media: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    edits = []
    for item in items:
        values = item.get("dcterms:isPartOf") or []
        if len(values) == 1 and values[0].get("type") == "literal":
            for start, (doi, title) in VOLUMES.items():
                if (values[0].get("@value") or "").startswith(start):
                    new = [{"type": "uri", "@id": doi, "o:label": title}]
                    edits.append(
                        edit("items", item, "dcterms:isPartOf", new, "issue 69")
                    )
        era = ERAS.get(item["o:id"])
        if era:
            old = item.get("dcterms:temporal") or []
            new = [{**shape(old[0]), "@value": era}]
            edits.append(edit("items", item, "dcterms:temporal", new, "issue 69"))
    for record in media:
        rights = (record.get("dcterms:rights") or [{}])[0].get("@value") or ""
        if rights.startswith("Bilddaten gemeinfrei") and not record.get(
            "dcterms:license"
        ):
            new = [{"type": "customvocab:16", "@value": PDM, "@language": "en"}]
            edits.append(edit("media", record, "dcterms:license", new, "issue 69"))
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
