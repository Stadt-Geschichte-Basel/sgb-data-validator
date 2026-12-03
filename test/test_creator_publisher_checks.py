"""Creator and publisher text warnings."""

import pytest

from sgb_validator.validation import validate_records
from sgb_validator.vocabularies import VocabularyLoader
from test.test_issue16_validation import create_minimal_item, create_minimal_media

VOCABULARIES = VocabularyLoader()


def literal(term: str, text: str) -> dict:
    return {
        "type": "literal",
        "property_id": 2,
        "property_label": term,
        "is_public": True,
        "@value": text,
    }


def link(term: str, url: str) -> dict:
    return {
        "type": "uri",
        "property_id": 2,
        "property_label": term,
        "is_public": True,
        "@id": url,
        "o:label": "Name",
    }


def messages(media: dict) -> list[str]:
    findings = validate_records([], [media], VOCABULARIES, check_collection=False)
    return [
        str(w)
        for w in findings.warnings
        if "dcterms:creator[" in str(w) or "dcterms:publisher[" in str(w)
    ]


def test_clean_values_give_no_warning() -> None:
    assert messages(create_minimal_media(1)) == []


@pytest.mark.parametrize(
    "text",
    [
        "Hans  Bertolf",
        " Hans Bertolf",
        "Hans Bertolf,",
        '"Hans Bertolf',
        "Hans\nBertolf",
        "-",
    ],
)
def test_untidy_creator_text_warns(text: str) -> None:
    media = create_minimal_media(2)
    media["dcterms:creator"] = [literal("Creator", text)]
    assert len(messages(media)) == 1


def test_non_breaking_space_warns() -> None:
    media = create_minimal_media(3)
    media["dcterms:publisher"] = [literal("Publisher", "Foto\xa0Wolf")]
    assert len(messages(media)) == 1


@pytest.mark.parametrize(
    "url",
    [
        "https://www.wikidata.org/wiki/Q117083?",
        "https://www.mkb.ch/de.html?gclid=abc",
        "https://www.mkb.ch/de.html?x=1&gad_source=1",
    ],
)
def test_link_with_tracking_warns(url: str) -> None:
    media = create_minimal_media(4)
    media["dcterms:publisher"] = [link("Publisher", url)]
    assert len(messages(media)) == 1


def test_plain_link_is_fine() -> None:
    media = create_minimal_media(5)
    media["dcterms:publisher"] = [link("Publisher", "https://www.hmb.ch/")]
    assert messages(media) == []


@pytest.mark.parametrize("term", ["dcterms:creator", "dcterms:publisher"])
def test_item_with_a_non_list_credit_does_not_abort(term: str) -> None:
    item = create_minimal_item(9)
    item[term] = 42
    findings = validate_records([item], [], VOCABULARIES, check_collection=False)
    assert findings.validated_items == 1
