"""Build the edit list that renames Data Story identifiers (forschung issue #277).

Rules:
    story-<slug>       -> ds-<slug>         (item)
    m-story-<slug>     -> m-<slug>          (media)
    m-ds-<slug>-NN_n   -> m-<slug>-NN_n     (media)

Read-only. Writes one JSON file that scripts/fix_dsp_readiness.py --edits applies.
The script stops when a new identifier already exists or occurs twice.

Usage:
    uv run python scripts/build_story_id_edits.py story_id_edits.json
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

RULES = {
    "items": [(re.compile(r"story-(?=\S)"), "ds-")],
    "media": [
        (re.compile(r"m-story-(?=\S)"), "m-"),
        (re.compile(r"m-ds-(?=\S)"), "m-"),
    ],
}


def identifiers(record: dict[str, Any]) -> list[dict[str, Any]]:
    return record.get("dcterms:identifier") or []


def new_identifier(kind: str, old: str) -> str | None:
    for pattern, prefix in RULES[kind]:
        if m := pattern.match(old):
            return prefix + old[m.end() :]
    return None


def build_edits(
    items: list[dict[str, Any]], media: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Return one edit per record to rename. Raise ValueError on a collision."""
    edits = []
    for kind, records in (("items", items), ("media", media)):
        for record in records:
            values = identifiers(record)
            if len(values) != 1 or not values[0].get("@value"):
                continue
            old = values[0]["@value"]
            new = new_identifier(kind, old)
            if new is None:
                continue
            edits.append(
                {
                    "kind": kind,
                    "id": record["o:id"],
                    "field": "dcterms:identifier",
                    "old": [{"type": "literal", "@value": old}],
                    "new": [{"type": "literal", "@value": new}],
                    "why": "issue 277",
                }
            )
    existing = Counter(
        v["@value"]
        for records in (items, media)
        for r in records
        for v in identifiers(r)
        if v.get("@value")
    )
    renamed = {e["old"][0]["@value"] for e in edits}
    targets = Counter(e["new"][0]["@value"] for e in edits)
    for new, count in targets.items():
        if count > 1:
            raise ValueError(f"New identifier {new!r} occurs {count} times")
        if existing[new] and new not in renamed:
            raise ValueError(f"New identifier {new!r} already exists")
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
    counts = Counter(e["kind"] for e in edits)
    print(f"{len(edits)} edits ({dict(counts)}) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
