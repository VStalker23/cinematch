"""Upload validation: checks real file contents, not just names or client-supplied MIME types.

Validation is structural. A file that passes is a well-formed PNG/JPEG/WebP, an MP4 container with the expected
boxes, or a UTF-8 WebVTT document. It does not prove a video's codecs play in every browser (H.264 + AAC is the
safest choice) and it does not prove you have the right to publish the content.
"""

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app.config import Settings


class UploadError(Exception):
    """Invalid upload. ``status`` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.message = message
        self.status = status


@dataclass(frozen=True)
class KindSpec:
    extensions: frozenset[str]
    limit_attr: str
    label: str


KINDS: dict[str, KindSpec] = {
    "poster": KindSpec(frozenset({".png", ".jpg", ".jpeg", ".webp"}), "max_poster_bytes", "poster image"),
    "video": KindSpec(frozenset({".mp4"}), "max_video_bytes", "MP4 video"),
    "subtitle": KindSpec(frozenset({".vtt"}), "max_subtitle_bytes", "WebVTT subtitle file"),
}

CONTENT_TYPES = {
    "png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "mp4": "video/mp4", "vtt": "text/vtt",
}

MIN_RIGHTS_LENGTH = 5


@dataclass
class Validated:
    ext: str  # canonical extension without the dot (png, jpg, webp, mp4, vtt)
    content_type: str
    duration_seconds: float | None = None


def limit_for(kind: str, settings: Settings) -> int:
    return getattr(settings, KINDS[kind].limit_attr)


def human_size(n: int) -> str:
    if n < 1024:
        return f"{n} bytes"
    value = float(n)
    for unit in ("KB", "MB", "GB"):
        value /= 1024
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}".replace(".0 ", " ")
    return f"{n} bytes"


def clean_filename(name: str | None) -> str | None:
    """Display-only metadata. Never used to build a storage path."""
    if not name:
        return None
    base = PurePosixPath(name.replace("\\", "/")).name
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    return base[:255] or None


def check_filename_extension(kind: str, filename: str | None) -> None:
    spec = KINDS[kind]
    ext = PurePosixPath((filename or "").replace("\\", "/")).suffix.lower()
    if ext not in spec.extensions:
        allowed = ", ".join(sorted(spec.extensions))
        raise UploadError(f"The file name must end with one of: {allowed} (a {spec.label}).")


# ---------- poster ----------
def _sniff_image(head: bytes) -> str | None:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def validate_poster(path: Path, filename: str | None) -> Validated:
    with path.open("rb") as f:
        detected = _sniff_image(f.read(16))
    if detected is None:
        raise UploadError("The file is not a valid PNG, JPEG or WebP image (SVG is not accepted for uploads).")
    claimed = PurePosixPath((filename or "").replace("\\", "/")).suffix.lower().lstrip(".")
    claimed = "jpg" if claimed == "jpeg" else claimed
    if claimed != detected:
        raise UploadError(f"The file extension .{claimed} does not match its contents ({detected.upper()}).")
    return Validated(detected, CONTENT_TYPES[detected])


# ---------- subtitles ----------
def validate_subtitle(path: Path, filename: str | None) -> Validated:
    data = path.read_bytes()  # capped at max_subtitle_bytes (default 1 MB)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UploadError("Subtitles must be UTF-8 encoded WebVTT.") from None
    if "\x00" in text:
        raise UploadError("The subtitle file contains binary data.")
    if not re.match(r"WEBVTT(?:[ \t\r\n]|$)", text):
        raise UploadError("The file is not WebVTT: it must start with the line 'WEBVTT'.")
    return Validated("vtt", CONTENT_TYPES["vtt"])


# ---------- MP4 ----------
MP4_BRANDS = {b"isom", b"iso2", b"iso3", b"iso4", b"iso5", b"iso6", b"mp41", b"mp42", b"avc1", b"M4V ", b"dash", b"MSNV"}
MAX_MOOV_BYTES = 32 * 1024 * 1024
MAX_TOP_LEVEL_BOXES = 100_000


def _mvhd_duration(moov: bytes) -> float | None:
    pos = 0
    while pos + 8 <= len(moov):
        size = int.from_bytes(moov[pos:pos + 4], "big")
        typ = moov[pos + 4:pos + 8]
        if size < 8 or pos + size > len(moov):
            return None
        if typ == b"mvhd":
            body = moov[pos + 8:pos + size]
            if not body:
                return None
            if body[0] == 1 and len(body) >= 32:
                timescale = int.from_bytes(body[20:24], "big")
                duration = int.from_bytes(body[24:32], "big")
            elif body[0] == 0 and len(body) >= 20:
                timescale = int.from_bytes(body[12:16], "big")
                duration = int.from_bytes(body[16:20], "big")
            else:
                return None
            if timescale <= 0:
                return None
            seconds = duration / timescale
            return round(seconds, 3) if 0 < seconds <= 86400 else None
        pos += size
    return None


def validate_mp4(path: Path, filename: str | None) -> Validated:
    total = path.stat().st_size
    seen: set[bytes] = set()
    duration = None
    with path.open("rb") as f:
        pos = 0
        for index in range(MAX_TOP_LEVEL_BOXES):
            if pos >= total:
                break
            f.seek(pos)
            header = f.read(16)
            if len(header) < 8:
                raise UploadError("The MP4 file is truncated or corrupt.")
            size = int.from_bytes(header[:4], "big")
            typ = header[4:8]
            header_len = 8
            if size == 1:
                if len(header) < 16:
                    raise UploadError("The MP4 file is truncated or corrupt.")
                size = int.from_bytes(header[8:16], "big")
                header_len = 16
            elif size == 0:
                size = total - pos
            if size < header_len or pos + size > total:
                raise UploadError("The MP4 file is truncated or corrupt (a box extends past the end of the file).")
            if index == 0:
                if typ != b"ftyp":
                    raise UploadError("The file is not an MP4: it does not start with an 'ftyp' box.")
                f.seek(pos + header_len)
                body = f.read(min(size - header_len, 256))
                brands = {body[:4]} | {body[i:i + 4] for i in range(8, len(body) - 3, 4)}
                if not brands & MP4_BRANDS:
                    raise UploadError("The file is a media container but not a supported MP4 brand (isom, mp41, mp42, avc1).")
            seen.add(typ)
            if typ == b"moov" and duration is None and size - header_len <= MAX_MOOV_BYTES:
                f.seek(pos + header_len)
                duration = _mvhd_duration(f.read(size - header_len))
            pos += size
    if b"moov" not in seen:
        raise UploadError("The MP4 has no 'moov' box (incomplete recording or not a playable MP4).")
    if b"mdat" not in seen:
        raise UploadError("The MP4 contains no media data ('mdat' box).")
    return Validated("mp4", CONTENT_TYPES["mp4"], duration_seconds=duration)


VALIDATORS = {"poster": validate_poster, "video": validate_mp4, "subtitle": validate_subtitle}


def validate(kind: str, path: Path, filename: str | None) -> Validated:
    check_filename_extension(kind, filename)
    return VALIDATORS[kind](path, filename)
