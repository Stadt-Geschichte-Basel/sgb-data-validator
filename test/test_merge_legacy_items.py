"""Check the helpers of the legacy merge script (issue 69, E3)."""

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from merge_legacy_items import image_size, media_payload  # noqa: E402


def lit(value, pid):
    return [{"type": "literal", "property_id": pid, "is_public": True, "@value": value}]


LIKE = {
    "o:id": 5,
    "o:item": {"o:id": 1},
    "o:is_public": True,
    "o:resource_template": {"o:id": 33},
    "o:source": "old.jpg",
    "o:sha256": "x",
    "dcterms:identifier": lit("m1_1", 10),
    "dcterms:title": lit("Bild (links)", 1),
    "dcterms:format": [
        {"type": "customvocab:15", "property_id": 9, "@value": "image/jpeg"}
    ],
    "dcterms:extent": lit("1000x2155", 25),
}


def test_payload_copies_metadata_and_sets_file_facts():
    data = media_payload(
        LIKE,
        source="new.tif",
        identifier="m1_1-neu",
        media_type="image/tiff",
        extent="1392 × 2940 px",
    )
    assert data["o:source"] == "new.tif" and data["o:ingester"] == "upload"
    assert "o:item" not in data and "o:sha256" not in data
    assert data["o:resource_template"] == {"o:id": 33}
    assert data["dcterms:identifier"][0]["@value"] == "m1_1-neu"
    assert data["dcterms:title"] == LIKE["dcterms:title"]
    assert data["dcterms:format"][0]["@value"] == "image/tiff"
    assert data["dcterms:format"][0]["type"] == "customvocab:15"
    assert data["dcterms:extent"][0]["@value"] == "1392 × 2940 px"


def test_payload_for_a_data_file_keeps_the_format_and_drops_the_extent():
    like = {
        **LIKE,
        "dcterms:format": [
            {**LIKE["dcterms:format"][0], "@value": "application/geo+json"}
        ],
    }
    data = media_payload(
        like,
        source="d.geojson",
        identifier="m1_4",
        media_type="application/json",
        extent=None,
        title="Geodaten",
        description=None,
    )
    assert data["dcterms:format"][0]["@value"] == "application/geo+json"
    assert "dcterms:extent" not in data
    assert data["dcterms:title"][0]["@value"] == "Geodaten"


def test_image_size_reads_jpeg_and_tiff(tmp_path):
    jpeg = tmp_path / "a.jpg"
    jpeg.write_bytes(
        b"\xff\xd8\xff\xc0\x00\x11\x08" + struct.pack(">HH", 20, 30) + b"\x00" * 20
    )
    assert image_size(jpeg) == "30 × 20 px"
    tiff = tmp_path / "a.tif"
    entries = struct.pack("<HHII", 256, 4, 1, 640) + struct.pack(
        "<HHIHH", 257, 3, 1, 480, 0
    )
    tiff.write_bytes(
        b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 2) + entries + b"\x00" * 4
    )
    assert image_size(tiff) == "640 × 480 px"
