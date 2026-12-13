"""Canonical single-post URL adapters. Network inspection happens after validation."""
import re
from urllib.parse import parse_qs, urlsplit

from ..common import UserError


def youtube_link(url, host):
    if host == "youtu.be":
        video = url.path.strip("/")
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if url.path == "/watch":
            video = parse_qs(url.query).get("v", [""])[0]
        elif re.fullmatch(r"/(?:shorts|live)/[^/]+/?", url.path):
            video = url.path.rstrip("/").rsplit("/", 1)[-1]
        else:
            return None
    else:
        return None
    if re.fullmatch(r"[\w-]{11}", video, re.ASCII):
        return f"https://www.youtube.com/watch?v={video}"
    return None


def tiktok_link(url, host):
    if host not in {"tiktok.com", "www.tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"}:
        return None
    if re.fullmatch(r"/(?:@[\w.-]+/(?:video|photo)/\d+|t/[\w-]+)/?", url.path, re.ASCII) or (
        host in {"vm.tiktok.com", "vt.tiktok.com"} and re.fullmatch(r"/[\w-]+/?", url.path, re.ASCII)
    ):
        return f"https://{host}{url.path}"
    return None


def instagram_link(url, host):
    if host in {"instagram.com", "www.instagram.com", "m.instagram.com"} and re.fullmatch(
        r"/(?:(?:p|reel|reels|tv)/[\w-]+|share/(?:reel/|p/)?[\w-]+)/?", url.path, re.ASCII,
    ):
        return f"https://{host}{url.path}"
    return None


def identify_url(value):
    try:
        url = urlsplit(value)
        host = (url.hostname or "").lower()
        if (url.scheme != "https" or url.username is not None or url.password is not None
                or url.port not in (None, 443) or any(ord(char) <= 32 for char in value) or "\\" in value):
            raise ValueError()
        if "list" in parse_qs(url.query, keep_blank_values=True):
            raise UserError("Playlists are not supported. Paste a single post link without a playlist.")
    except ValueError:
        raise UserError("Paste a valid HTTPS post link without credentials.") from None
    for name, adapter in [("YouTube", youtube_link), ("TikTok", tiktok_link), ("Instagram", instagram_link)]:
        canonical = adapter(url, host)
        if canonical:
            return name, canonical
    raise UserError("Use a single YouTube video or Short, TikTok post, or Instagram post or Reel. Profiles and playlists are not supported.")
