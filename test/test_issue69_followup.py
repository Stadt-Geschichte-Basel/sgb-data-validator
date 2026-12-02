"""Check the follow-up edits and the isPartOf rule of issue 69."""

import sys
from pathlib import Path

from test_issue16_validation import create_minimal_item
from test_issue57_dsp_checks import errors_for, findings, prop

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from build_issue69_followup_edits import BY, BY_SA, build_edits  # noqa: E402

EMONO8 = "https://emono.unibas.ch/stadtgeschichtebasel/catalog/book/band8"
DOI8 = "https://doi.org/10.21255/sgb-08-796384"
DOI4 = "https://doi.org/10.21255/sgb-04-283636"


def part_of(uri, label=None):
    value = {"type": "uri", "property_id": 33, "is_public": True, "@id": uri}
    return [{**value, "o:label": label}] if label else [value]


def lic(uri):
    return [{"type": "customvocab:16", "@value": uri, "@language": "en"}]


def rights(text):
    return [{"type": "literal", "@value": text}]


def test_emono_volume_link_becomes_the_volume_doi():
    items = [
        {"o:id": 1, "dcterms:isPartOf": part_of(EMONO8, "Auf dem Weg ins Jetzt")},
        {
            "o:id": 2,
            "dcterms:isPartOf": part_of(DOI8, "Auf dem Weg ins Jetzt. Seit 1960"),
        },
    ]
    [change] = build_edits(items, [])
    assert change["id"] == 1
    assert change["old"] == [
        {"type": "uri", "@id": EMONO8, "o:label": "Auf dem Weg ins Jetzt"}
    ]
    assert change["new"] == [
        {"type": "uri", "@id": DOI8, "o:label": "Auf dem Weg ins Jetzt. Seit 1960"}
    ]


def test_emono_link_keeps_its_label_without_a_doi_twin():
    items = [
        {"o:id": 1, "dcterms:isPartOf": part_of(EMONO8.replace("8", "4"), "Band 4")}
    ]
    [change] = build_edits(items, [])
    assert change["new"] == [{"type": "uri", "@id": DOI4, "o:label": "Band 4"}]


def test_doi_links_and_other_records_stay():
    items = [{"o:id": 1, "dcterms:isPartOf": part_of(DOI8)}, {"o:id": 2}]
    media = [
        {"o:id": 3, "dcterms:rights": rights("CC BY 4.0"), "dcterms:license": lic(BY)},
        {"o:id": 4, "dcterms:rights": rights("CC BY-SA 4.0")},
    ]
    assert build_edits(items, media) == []


def test_license_follows_the_rights_text():
    media = [
        {
            "o:id": 5,
            "dcterms:rights": rights("CC BY-SA 4.0"),
            "dcterms:license": lic(BY),
        }
    ]
    [change] = build_edits([], media)
    assert change["field"] == "dcterms:license"
    assert change["new"] == [{"type": "customvocab:16", "@value": BY_SA}]


def test_media_take_the_era_of_the_parent():
    era = [{"type": "customvocab:14", "@value": "20. Jahrhundert", "@language": "de"}]
    both = [{**era[0], "@value": "19. Jahrhundert"}, era[0]]
    items = [{"o:id": 1, "dcterms:temporal": era}]
    media = [{"o:id": 2, "o:item": {"o:id": 1}, "dcterms:temporal": both}]
    [change] = build_edits(items, media)
    assert (change["id"], change["field"]) == (2, "dcterms:temporal")
    assert change["new"] == [{"type": "customvocab:14", "@value": "20. Jahrhundert"}]


def test_kept_era_carries_its_visibility():
    era = {"type": "customvocab:14", "@value": "20. Jahrhundert", "is_public": False}
    other = {**era, "@value": "19. Jahrhundert", "is_public": True}
    items = [{"o:id": 1, "dcterms:temporal": [era]}]
    media = [{"o:id": 2, "o:item": {"o:id": 1}, "dcterms:temporal": [other, era]}]
    [change] = build_edits(items, media)
    assert change["new"] == [
        {"type": "customvocab:14", "@value": "20. Jahrhundert", "is_public": False}
    ]


def test_eras_stay_without_a_parent_era():
    uris = [{"type": "uri", "@id": "https://example.org/a"}]
    uris.append({"type": "uri", "@id": "https://example.org/b"})
    items = [{"o:id": 1, "dcterms:temporal": [{"type": "uri", "@id": "x"}]}]
    media = [
        {"o:id": 2, "o:item": {"o:id": 1}, "dcterms:temporal": uris},
        {"o:id": 3, "o:item": {"o:id": 9}, "dcterms:temporal": uris},
    ]
    assert build_edits(items, media) == []


def test_item_language_comes_from_its_media():
    items = [{"o:id": 1, "dcterms:language": rights("1960")}]
    media = [{"o:id": 2, "o:item": {"o:id": 1}, "dcterms:language": rights("de")}]
    [change] = build_edits(items, media)
    assert (change["id"], change["field"]) == (1, "dcterms:language")
    assert change["new"] == [{"type": "literal", "@value": "de"}]


def test_valid_item_language_stays():
    items = [{"o:id": 1, "dcterms:language": rights("en")}]
    media = [{"o:id": 2, "o:item": {"o:id": 1}, "dcterms:language": rights("de")}]
    assert build_edits(items, media) == []


def test_is_part_of_must_link_a_doi():
    item = create_minimal_item(1)
    item["dcterms:isPartOf"] = [prop(type="uri", **{"@id": EMONO8})]
    [error] = errors_for(findings(item=item), "dcterms:isPartOf")
    assert error.error == f"Link the DOI (https://doi.org/...), not {EMONO8}"


def test_is_part_of_doi_passes():
    item = create_minimal_item(1)
    item["dcterms:isPartOf"] = [prop(type="uri", **{"@id": DOI8})]
    assert not errors_for(findings(item=item), "dcterms:isPartOf")
