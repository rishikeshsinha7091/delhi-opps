"""URL canonicalisation and stable listing IDs.

The same posting is often linked with tracking params, http vs https, `www.`,
mobile hosts, trailing slashes or fragments. All of those must map to one ID so
dedupe works across sources and across runs.
"""
from __future__ import annotations

import hashlib
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Query params that never identify the posting itself.
_TRACKING_PARAMS = {
    "ref", "ref_", "referrer", "source", "src", "fbclid", "gclid", "dclid", "msclkid",
    "mc_cid", "mc_eid", "igshid", "si", "trk", "trackingid", "lipi", "share",
    "utm", "_hsenc", "_hsmi", "campaign",
}
_TRACKING_PREFIXES = ("utm_", "pk_", "hsa_")
_HOST_PREFIXES = ("www.", "m.", "amp.")


def normalize_url(url: str) -> str:
    """Return a canonical form of `url` for identity comparison (not for display)."""
    url = (url or "").strip()
    if not url:
        raise ValueError("empty url")
    if "://" not in url:
        url = "https://" + url

    parts = urlsplit(url)
    scheme = "https" if parts.scheme in ("http", "https") else parts.scheme.lower()

    host = (parts.hostname or "").lower().rstrip(".")
    for prefix in _HOST_PREFIXES:
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    if not host:
        raise ValueError(f"url has no host: {url!r}")
    port = parts.port
    netloc = host if port in (None, 80, 443) else f"{host}:{port}"

    path = parts.path or "/"
    while "//" in path:
        path = path.replace("//", "/")
    if len(path) > 1:
        path = path.rstrip("/")

    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS and not k.lower().startswith(_TRACKING_PREFIXES)
    ]
    query = urlencode(sorted(query_pairs))

    return urlunsplit((scheme, netloc, path, query, ""))


def stable_id(url: str) -> str:
    """16-hex-char ID derived from the normalised URL."""
    return hashlib.sha1(normalize_url(url).encode("utf-8")).hexdigest()[:16]


def content_hash(*parts: str | None) -> str:
    """Hash of candidate text, used to skip re-extracting unchanged items."""
    joined = "\x1f".join((p or "").strip() for p in parts)
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()[:16]
