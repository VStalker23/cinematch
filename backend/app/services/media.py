"""Local media resolution and remote-origin checks. No URL is ever fetched by the backend."""

from pathlib import Path
from urllib.parse import urlsplit

from app.config import Settings
from app.services import storage

LOCAL_EXTENSIONS = {
    ".mp4": "video/mp4",
    ".vtt": "text/vtt",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}
VIDEO_EXTENSIONS = {".mp4"}
SUBTITLE_EXTENSIONS = {".vtt"}
POSTER_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}


def is_remote(ref: str) -> bool:
    return ref.lower().startswith(("http://", "https://"))


def is_valid_object_ref(ref: str, kind: str) -> bool:
    match = storage.OBJECT_REF_RE.match(ref)
    return bool(match and match.group(1) == kind)


def remote_origin(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    port = f":{parts.port}" if parts.port and parts.port != 443 else ""
    return f"https://{parts.hostname.lower()}{port}"


def is_trusted_remote(url: str, settings: Settings) -> bool:
    origin = remote_origin(url)
    trusted = {o.lower() for o in settings.trusted_video_origin_list}
    return origin is not None and origin in trusted and urlsplit(url).path.lower().endswith(".mp4")


def check_local_ref_syntax(ref: str, allowed: set[str]) -> str | None:
    """Returns an error message, or None when the relative reference is syntactically safe."""
    if not ref or len(ref) > 300:
        return "Reference must be 1-300 characters"
    if "\\" in ref or "\x00" in ref or ref.startswith("/") or ":" in ref:
        return "Reference must be a relative path using forward slashes"
    if any(part in ("", ".", "..") for part in ref.split("/")):
        return "Reference must not contain empty, '.' or '..' segments"
    if Path(ref).suffix.lower() not in allowed:
        return f"Reference must end with one of: {', '.join(sorted(allowed))}"
    return None


def resolve_local(ref: str | None, settings: Settings, allowed: set[str]) -> Path | None:
    """Resolve a reference under MEDIA_ROOT. Returns None for anything unsafe or missing."""
    if not ref or is_remote(ref) or check_local_ref_syntax(ref, allowed) is not None:
        return None
    root = settings.media_path
    try:
        candidate = (root / ref).resolve()
    except (OSError, ValueError):
        return None
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def media_type(path: Path) -> str:
    return LOCAL_EXTENSIONS.get(path.suffix.lower(), "application/octet-stream")


def video_availability(movie, settings: Settings) -> tuple[bool, str, str | None]:
    """(playable, human reason, kind) based on real state, not on stored hopes."""
    if not movie.is_active:
        return False, "This title is not currently active in the catalog.", None
    ref = movie.video_ref
    if not ref:
        return False, "No video has been configured for this title.", None
    if is_remote(ref):
        if is_trusted_remote(ref, settings):
            return True, "Streams from an administrator-approved HTTPS host.", "remote"
        return False, "Video host is not in the trusted origins list.", None
    if storage.is_object_ref(ref):
        if settings.storage_backend == "s3" and storage.OBJECT_REF_RE.match(ref):
            return True, "Streams from the configured object storage.", "object"
        return False, "This video is stored in object storage, which is not configured on this server.", None
    if resolve_local(ref, settings, VIDEO_EXTENSIONS) is None:
        return False, "Video file is not present in the media directory.", None
    return True, "Playable from the local media directory.", "local"
