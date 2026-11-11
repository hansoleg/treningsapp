"""Bilder i chatten.

Appen gjør bildene mindre (JPEG, maks ca. 1600 px) før de sendes. Her lagres de som filer på
disken, i én mappe per bruker. I samtalen lagres bare filnavnet ({"type": "app_image"}), og bildet
legges inn igjen hver gang samtalen sendes til Claude. Takket være prompt caching koster et bilde
nesten ingenting etter første gang.
"""

import base64
import binascii
import re
import secrets
import shutil
from pathlib import Path

from . import db

IMAGE_DIR = db.DATA_DIR / "images"
MAX_IMAGES = 6
MAX_BYTES = 3_000_000
NAME = re.compile(r"^[0-9a-f]{24}\.jpg$")


class ImageError(ValueError):
    pass


def _user_dir(user_id: int | None = None) -> Path:
    return IMAGE_DIR / str(user_id or db.uid())


def save(b64: str) -> str:
    """Lagrer ett bilde (base64-JPEG fra appen) og returnerer filnavnet."""
    try:
        data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise ImageError("Ugyldig bilde")
    if not data.startswith(b"\xff\xd8"):
        raise ImageError("Bildet må være JPEG")
    if len(data) > MAX_BYTES:
        raise ImageError("Bildet er for stort")
    name = f"{secrets.token_hex(12)}.jpg"
    folder = _user_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    return name


def path(name: str) -> Path | None:
    """Filen til et av brukerens egne bilder, eller None."""
    if not NAME.match(name):
        return None
    p = _user_dir() / name
    return p if p.is_file() else None


def to_api(content: list) -> list:
    """Bytter app_image-blokker ut med selve bildet før samtalen sendes til Claude."""
    out = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "app_image":
            p = path(block["file"])
            if p:
                out.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                         "data": base64.b64encode(p.read_bytes()).decode()}})
            else:
                out.append({"type": "text", "text": "[bilde som ikke finnes lenger]"})
        else:
            out.append(block)
    return out


def delete_user_images(user_id: int) -> None:
    shutil.rmtree(_user_dir(user_id), ignore_errors=True)
