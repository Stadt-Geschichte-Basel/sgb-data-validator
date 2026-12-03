"""Add the single frames of an animated GIF media as new media (one-off job).

Media 14108 (m-kirche-18_1) on item 14107 is an animated GIF with four frames.
Frame 4 is blank white and is skipped. Each other frame becomes a full-canvas
PNG media on the same item. The GIF stays.
A frame media copies the metadata of the GIF media, with its own identifier,
title, description, format and extent.

Preview by default. It downloads the GIF into the backup folder and checks its
SHA-256. --apply --exclusive-write writes. Every created media is read back
with its file size and SHA-256.

Usage:
    uv run --with pillow python scripts/add_gif_frames.py
    uv run --with pillow python scripts/add_gif_frames.py --apply --exclusive-write
"""

import argparse
import hashlib
import os
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from PIL import Image, ImageSequence

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sgb_validator.api import Omeka  # noqa: E402
from sgb_validator.changes import ref_id, writable  # noqa: E402
from sgb_validator.transformations import format_extent  # noqa: E402
from sgb_validator.writes import (  # noqa: E402
    create_record,
    require_exclusive_write,
    update_record,
)

GIF_MEDIA = 14108
ITEM = 14107
NOTE = "(Metadaten mit KI-Unterstützung erstellt.)"


def set_literal(record: dict[str, Any], field: str, value: str) -> None:
    """Replace the first value of a field, keep its shape."""
    values = record.get(field) or []
    if values:
        record[field] = [{**values[0], "@value": value}]


def extract_frames(gif: Path, folder: Path) -> list[Path]:
    """Save each frame as a full-canvas PNG. Pillow applies offsets and disposal.

    A frame with one flat colour has no content. Skip it and say so.
    """
    paths = []
    with Image.open(gif) as image:
        for index, frame in enumerate(ImageSequence.Iterator(image), start=1):
            rgba = frame.convert("RGBA")
            if len(rgba.getcolors(1 << 24) or []) == 1:
                print(f"Skip frame {index}: one flat colour, no content")
                continue
            path = folder / f"{gif.stem}_frame{index}.png"
            rgba.save(path, format="PNG")
            paths.append(path)
    return paths


def frame_payload(
    like: dict[str, Any], *, number: int, total: int, path: Path
) -> dict[str, Any]:
    """Omeka JSON for the frame media, copied from the GIF media."""
    data = writable("media", like)
    for key in ("o:item", "o:media", "o:item_set", "o:site", "o:thumbnail"):
        data.pop(key, None)
    base_id = like["dcterms:identifier"][0]["@value"].rsplit("_", 1)[0]
    gif_id = like["dcterms:identifier"][0]["@value"]
    title = like["dcterms:title"][0]["@value"]
    text = like["dcterms:description"][0]["@value"].replace(NOTE, "").rstrip()
    with Image.open(path) as image:
        extent = format_extent(image.width, image.height, "px")
    data.update({"o:ingester": "upload", "o:source": path.name})
    set_literal(data, "dcterms:identifier", f"{base_id}_{number + 1}")
    set_literal(data, "dcterms:title", f"{title} (Zeitschnitt {number} von {total})")
    set_literal(
        data,
        "dcterms:description",
        f"{text}\n\nEinzelbild {number} von {total} der Animation {gif_id}.\n\n{NOTE}",
    )
    set_literal(data, "dcterms:format", "image/png")
    set_literal(data, "dcterms:extent", extent)
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--exclusive-write", action="store_true")
    parser.add_argument("--backup-dir", type=Path, default=ROOT / "backups")
    args = parser.parse_args()
    require_exclusive_write(args.apply, args.exclusive_write)
    load_dotenv(ROOT / ".env")
    folder = args.backup_dir / f"gif_frames_{datetime.now():%Y%m%d_%H%M%S}"
    folder.mkdir(parents=True, mode=0o700)
    with Omeka(
        os.environ["OMEKA_URL"],
        os.environ["KEY_IDENTITY"],
        os.environ["KEY_CREDENTIAL"],
    ) as api:
        gif_media = api.get("media", GIF_MEDIA)
        if ref_id(gif_media["o:item"]) != ITEM:
            raise RuntimeError(f"media/{GIF_MEDIA} is not on items/{ITEM}")
        if gif_media.get("o:media_type") != "image/gif":
            raise RuntimeError(f"media/{GIF_MEDIA} is not a GIF")
        item = api.get("items", ITEM)
        gif = folder / f"{GIF_MEDIA}.gif"
        urllib.request.urlretrieve(gif_media["o:original_url"], gif)
        if hashlib.sha256(gif.read_bytes()).hexdigest() != gif_media["o:sha256"]:
            raise RuntimeError(f"media/{GIF_MEDIA}: downloaded file differs")
        frames = extract_frames(gif, folder)
        print(f"Backup and frames: {folder}")
        created: list[int] = []
        for number, path in enumerate(frames, start=1):
            payload = frame_payload(
                gif_media, number=number, total=len(frames), path=path
            )
            print(
                f"{payload['dcterms:identifier'][0]['@value']}: {path.name} "
                f"({payload['dcterms:extent'][0]['@value']}) "
                f"«{payload['dcterms:title'][0]['@value']}»"
            )
            result = create_record(
                api,
                "media",
                payload,
                target_id=ITEM,
                file=path,
                apply=args.apply,
            )
            if args.apply:
                created.append(result["o:id"])
                print(f"  created and verified media/{result['o:id']}")
        if args.apply:
            live = [ref_id(r) for r in item.get("o:media", [])]
            update_record(
                api,
                "items",
                api.get("items", ITEM),
                {**item, "o:media": [{"o:id": rid} for rid in live + created]},
                apply=True,
                backup_dir=folder,
                skip_recent_hours=0,
                exclusive_write=True,
            )
            final = api.get("items", ITEM)
            print("Media order:", [ref_id(r) for r in final["o:media"]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
