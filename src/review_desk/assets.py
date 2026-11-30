"""Images inside a packet directory, served same-origin at /p/<id>/asset/<relpath>.

Only .png .jpg .jpeg .webp .gif, and only when the leading bytes match the extension (so a script renamed to .png is
refused). No SVG. The path is resolved (symlinks followed) and must stay inside the packet directory.
"""
from __future__ import annotations

from pathlib import Path

from .fsutil import read_regular

MAX_ASSET_BYTES = 20 * 1024 * 1024


class AssetError(Exception):
    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code, self.msg = code, msg


EXT_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}


def sniff(data: bytes) -> str | None:
    """Content type by magic bytes, or None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def read_asset(packet_dir: Path, rel: str) -> tuple[bytes, str]:
    """Bytes and content type of an image under packet_dir, or AssetError (404 for anything not servable)."""
    if not rel or "\x00" in rel or "\\" in rel or rel.startswith("/") or any(s in ("..", "") for s in rel.split("/")):
        raise AssetError(404, "no such image")
    ctype = EXT_TYPES.get(Path(rel).suffix.lower())
    if ctype is None:
        raise AssetError(404, "no such image")
    root = Path(packet_dir).resolve()
    try:
        target = (root / rel).resolve()
        target.relative_to(root)
    except (ValueError, OSError, RuntimeError):
        raise AssetError(404, "no such image")
    try:
        data = read_regular(target, MAX_ASSET_BYTES)
    except OSError as ex:
        if getattr(ex, "errno", None) == 27:  # EFBIG
            raise AssetError(413, "image too large")
        raise AssetError(404, "no such image")
    if sniff(data) != ctype:
        raise AssetError(404, "no such image")
    return data, ctype
