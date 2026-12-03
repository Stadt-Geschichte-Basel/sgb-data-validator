"""Check the extent helpers and the per-record rules (issue 69)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from build_extent_edits import Tools, build, parse_extent, plan_media  # noqa: E402

from sgb_validator.transformations import (  # noqa: E402
    EXTENT_RE,
    PLACEHOLDER_EXTENT_RE,
    format_extent,
)


def test_format_extent():
    assert format_extent(1920.4, 1080.6, "px") == "1920 × 1081 px"
    assert format_extent(27.3399, 2.4, "mm") == "27.34 × 2.4 mm"
    assert format_extent(155.0, 99.001, "mm") == "155 × 99 mm"
    assert format_extent(210, 297.01, "mm") == "210 × 297.01 mm"


def test_extent_patterns():
    for ok in ("1 × 2 px", "27.34 × 2.4 mm", "155 × 99 mm"):
        assert EXTENT_RE.fullmatch(ok)
    for bad in ("1x2 px", "1 × 2", "1 × 2 mm ", "1.50 × 2 mm", "01 × 2 px", "tbd"):
        assert not EXTENT_RE.fullmatch(bad)
    two = "1701 × 1294 px / 1193 × 720 px"
    assert PLACEHOLDER_EXTENT_RE.fullmatch(two) and not EXTENT_RE.fullmatch(two)


def test_parse_extent():
    assert parse_extent("10'430 x 8348") == [(10430.0, 8348.0, None)]
    assert parse_extent("10’430×8348 PX") == [(10430.0, 8348.0, "px")]
    messy = "\N{LEFT-TO-RIGHT EMBEDDING}1\N{NO-BREAK SPACE}X\N{NARROW NO-BREAK SPACE}2"
    assert parse_extent(messy + "\N{LEFT-TO-RIGHT MARK} mm") == [(1.0, 2.0, "mm")]
    assert parse_extent("27.34 x 2.4mm") == [(27.34, 2.4, "mm")]
    assert parse_extent("1701 x 1294 / 1193 x 720") == [
        (1701.0, 1294.0, None),
        (1193.0, 720.0, None),
    ]
    for bad in ("1787", "-", "tbd", "", "1 x 2 x 3", "1 x 2 cm"):
        assert parse_extent(bad) is None


def lit(value, kind="literal"):
    return [{"type": kind, "@value": value}]


def media(rid, media_type, extent=None, fmt=None, source="a.bin", sha="s"):
    record = {
        "o:id": rid,
        "o:media_type": media_type,
        "o:source": source,
        "o:sha256": sha,
        "dcterms:identifier": lit(f"m{rid}"),
    }
    if extent is not None:
        record["dcterms:extent"] = lit(extent)
    if fmt is not None:
        record["dcterms:format"] = lit(fmt, "customvocab:18")
    return record


def no_files(record):
    raise AssertionError("must not read a file")


NONE = Tools(no_files, no_files, no_files)


def new_of(rows, field="dcterms:extent"):
    return [r["edit"]["new"] for r in rows if r["field"] == field and r["edit"]]


def test_placeholder_rules_read_no_file():
    holder = "sgb-fdp-platzhalter.png"
    rows, errors = plan_media(media(1, "image/png", "TBD", source=holder), NONE)
    assert new_of(rows) == [[]] and not errors
    rec = media(2, "image/png", "1701 x 1294 / 1193 x 720", source=holder)
    rows, _ = plan_media(rec, NONE)
    assert new_of(rows) == [lit("1701 × 1294 px / 1193 × 720 px")]
    rows, errors = plan_media(media(3, "image/png", "big", source=holder), NONE)
    assert errors and not rows
    rows, _ = plan_media(media(4, "image/png", "5 × 6 px", source=holder), NONE)
    assert rows[0]["edit"] is None


def test_raster_with_matching_format_is_not_measured():
    rec = media(5, "image/jpeg", "10'430 x 8348", fmt="image/jpeg")
    rows, _ = plan_media(rec, NONE)
    assert new_of(rows) == [lit("10430 × 8348 px")]
    assert rows[0]["edit"]["old"] == lit("10'430 x 8348")


def test_raster_is_measured_when_needed():
    tools = Tools(no_files, lambda r: (1787, 1200, "image/tiff"), no_files)
    rows, errors = plan_media(media(6, "image/tiff", "1787", fmt="image/tiff"), tools)
    assert new_of(rows) == [lit("1787 × 1200 px")] and not errors
    rows, _ = plan_media(media(7, "image/tiff", "1 x 2", fmt="image/jpeg"), tools)
    assert new_of(rows, "dcterms:format") == [lit("image/tiff", "customvocab:18")]
    assert new_of(rows) == [lit("1787 × 1200 px")]


def test_raster_stops_when_pillow_disagrees():
    tools = Tools(no_files, lambda r: (1, 1, "image/png"), no_files)
    rows, errors = plan_media(media(8, "image/tiff", None), tools)
    assert errors and not rows


def test_pdf_is_measured_and_noted():
    tools = Tools(lambda r: (155.0, 99.0, True), no_files, no_files)
    pdf = "application/pdf"
    rows, _ = plan_media(media(9, pdf, "-", fmt=pdf), tools)
    assert new_of(rows) == [lit("155 × 99 mm")]
    assert rows[0]["note"] == "pages differ"
    rows, _ = plan_media(media(10, pdf, "210 x 300 mm", fmt=pdf), tools)
    assert rows[0]["note"].startswith("pages differ; was 210 x 300 mm, diff")
    rows, _ = plan_media(media(11, pdf, fmt=pdf), tools)
    assert rows[0]["rule"] == "pdf extent added"
    assert rows[0]["edit"]["old"] == []


def test_pdf_format_is_fixed():
    tools = Tools(lambda r: (155.0, 99.0, False), no_files, no_files)
    rows, _ = plan_media(media(15, "application/pdf", "1 x 2", fmt="image/tiff"), tools)
    assert new_of(rows, "dcterms:format") == [lit("application/pdf", "customvocab:18")]


def test_zero_size_is_measured():
    tools = Tools(no_files, lambda r: (30, 20, "image/jpeg"), no_files)
    rows, _ = plan_media(media(16, "image/jpeg", "0 x 20", fmt="image/jpeg"), tools)
    assert new_of(rows) == [lit("30 × 20 px")]


def test_data_files():
    geo = Tools(no_files, no_files, lambda r: "FeatureCollection")
    rows, _ = plan_media(media(12, "application/json", source="a.geojson"), geo)
    assert new_of(rows, "dcterms:format") == [
        [{**lit("application/geo+json", "customvocab:15")[0], "@language": "en"}]
    ]
    assert not new_of(rows)
    rows, _ = plan_media(media(13, "text/csv", source="a.csv"), NONE)
    assert new_of(rows, "dcterms:format") == [
        [{**lit("text/csv", "customvocab:15")[0], "@language": "en"}]
    ]
    other = Tools(no_files, no_files, lambda r: None)
    _, errors = plan_media(media(14, "application/json", source="a.json"), other)
    assert errors
    rows, _ = plan_media(media(15, "text/csv", "5", "text/csv", source="a.csv"), NONE)
    assert rows[0]["rule"] == "data file has extent" and rows[0]["edit"] is None


def test_build_collects_errors_and_keeps_good_records():
    tools = Tools(no_files, lambda r: (1, 1, "image/png"), no_files)
    good = media(20, "image/jpeg", "1 x 2", fmt="image/jpeg")
    edits, table, errors = build([media(21, "image/tiff"), good], tools)
    assert [e["id"] for e in edits] == [20]
    assert len(errors) == 1 and table[0]["rule"] == "error"
