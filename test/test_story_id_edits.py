import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from build_story_id_edits import build_edits  # noqa: E402


def rec(i, ident):
    return {"o:id": i, "dcterms:identifier": [{"type": "literal", "@value": ident}]}


def test_renames_story_and_media_identifiers():
    items = [rec(1, "story-seide"), rec(2, "ds-seide-13"), rec(3, "abb1")]
    media = [rec(10, "m-story-seide"), rec(11, "m-ds-seide-13_1"), rec(12, "m1")]
    got = {
        (e["kind"], e["id"]): e["new"][0]["@value"] for e in build_edits(items, media)
    }
    assert got == {
        ("items", 1): "ds-seide",
        ("media", 10): "m-seide",
        ("media", 11): "m-seide-13_1",
    }


def test_rerun_after_rename_is_empty():
    assert build_edits([rec(1, "ds-seide")], [rec(10, "m-seide")]) == []


def test_existing_target_stops():
    with pytest.raises(ValueError, match="already exists"):
        build_edits([rec(1, "story-seide"), rec(2, "ds-seide")], [])
