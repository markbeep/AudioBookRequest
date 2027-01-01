from urllib.parse import urlsplit

from fastapi import HTTPException


def validate_upstream_url(url: str, base: bool = False) -> None:
    """Raise 400 unless url is http(s) with a host and no fragment (and no query for a base URL)."""
    if not url:
        return
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises ValueError on an invalid port
        valid = (
            parts.scheme in ("http", "https")
            and bool(parts.hostname)
            and "#" not in url
            and not (base and "?" in url)
        )
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(
            status_code=400,
            detail="Invalid URL: use http:// or https:// with a host"
            + (", no query (?)" if base else "")
            + " and no fragment (#)",
        )
