"""The creator and publisher edit builder keeps what it must keep."""

import importlib.util
from pathlib import Path
from typing import Any

SCRIPT = Path(__file__).resolve().parent.parent / "scripts"
spec = importlib.util.spec_from_file_location(
    "build_creator_publisher_edits", SCRIPT / "build_creator_publisher_edits.py"
)
assert spec and spec.loader
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def literal(text: str, public: bool = True) -> dict[str, Any]:
    return {"type": "literal", "@value": text, "is_public": public}


def link(label: str, url: str) -> dict[str, Any]:
    return {"type": "uri", "@id": url, "o:label": label, "is_public": True}


def run(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    plan = builder.Plan([("media", r) for r in records])
    edits, _ = builder.build("media", records, plan, True)
    return edits


def test_fragment_of_a_link_stays() -> None:
    url = "https://example.org/catalogue/object#image-2"
    assert builder.clean_link(url) == url
    assert builder.clean_link("https://www.mkb.ch/de.html?gclid=1#a") == (
        "https://www.mkb.ch/de.html#a"
    )


def test_wikidata_is_checked_on_the_host() -> None:
    assert builder.is_wikidata("https://www.wikidata.org/wiki/Q1")
    assert not builder.is_wikidata("https://museum.example/p?source=wikidata.org")


def test_single_path_component_is_a_deep_link() -> None:
    assert builder.is_deep("https://museum.example/object-42")
    assert builder.is_deep("https://museum.example/?id=7")
    assert not builder.is_deep("https://museum.example/")


def test_dates_stay_when_the_link_is_not_wikidata() -> None:
    site = "https://museum.example/"
    records = [
        {"o:id": 1, "dcterms:creator": [link("Emanuel Büchel", site)]},
        {"o:id": 2, "dcterms:creator": [literal("Emanuel Büchel (1705–1775)")]},
    ]
    assert run(records) == []


def test_dates_go_when_the_link_is_wikidata() -> None:
    qid = "https://www.wikidata.org/wiki/Q117083"
    records = [
        {"o:id": 1, "dcterms:creator": [link("Emanuel Büchel", qid)]},
        {"o:id": 2, "dcterms:creator": [literal("Emanuel Büchel (1705–1775)")]},
    ]
    edits = run(records)
    assert [e["id"] for e in edits] == [2]
    assert edits[0]["new"][0]["@id"] == qid


def test_note_keeps_the_visibility_of_each_description() -> None:
    record = {
        "o:id": 3,
        "dcterms:creator": [literal("Fotomontage")],
        "dcterms:description": [literal("Text", True), literal("Intern", False)],
    }
    edit = next(e for e in run([record]) if e["field"] == "dcterms:description")
    assert [v["is_public"] for v in edit["new"]] == [True, False]
    assert edit["new"][0]["@value"].endswith("Bearbeitung: Fotomontage")


def test_dropped_publisher_stays_dropped() -> None:
    record = {
        "o:id": 4,
        "dcterms:creator": [literal("Joe Rohrer, bildebene.ch"), literal("Privat")],
        "dcterms:publisher": [literal("Joe Rohrer, bildebene.ch")],
    }
    edits = {e["field"]: e for e in run([record])}
    assert edits["dcterms:publisher"]["new"] == []
    note = edits["dcterms:description"]["new"][0]["@value"]
    assert "Urheber angegeben als „Privat“" in note
