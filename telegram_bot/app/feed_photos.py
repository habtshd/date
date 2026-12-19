"""Photos for the public Explore (Telegraph) page.

Telegraph can only show images that have a web address, but most members' photos are
Telegram files. For each person on the page the bot makes a small copy and stores it on
our backend under a random address:

* photo set to PUBLIC  -> a clear copy;
* photo set to PRIVATE -> a pixelated, blurred copy, so the face can't be made out.
  The clear photo is still only shown inside the bot, to people they allowed.

Copies are found again by a key made from the photo itself, so each photo is only
downloaded and processed once.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import logging
from typing import Any, Optional

import httpx
from PIL import Image, ImageFilter

logger = logging.getLogger(__name__)

MAX_SIDE = 720            # copies are at most 720 px on the long side
PIXELS_ACROSS = 14        # private photos are reduced to 14 px across before blurring
MAX_DOWNLOAD = 10 * 1024 * 1024

_cache: dict[str, str] = {}  # key -> web address
_locks: dict[str, asyncio.Lock] = {}
_running: set[asyncio.Task] = set()  # keeps unfinished copies alive after the page is built


def photo_kind(profile: dict[str, Any]) -> str:
    """'public' or 'blurred', from the owner's own setting (the page is public)."""
    vis = str(profile.get("photoVisibility") or profile.get("photo_visibility") or "").upper()
    return "public" if vis == "PUBLIC" else "blurred"


def photo_source(profile: dict[str, Any]) -> str:
    """The owner's photo: a Telegram file id or a web address ('' if none)."""
    for key in ("photoFileId", "photo_file_id"):
        value = str(profile.get(key) or "").strip()
        if value:
            return value
    candidates = [profile.get("photo_url"), profile.get("photoUrl")]
    for ph in profile.get("photos") or []:
        candidates.append(ph.get("url") if isinstance(ph, dict) else ph)
    for url in candidates:
        url = str(url or "").strip()
        if url.startswith(("http://", "https://")) and not any(h in url for h in ("localhost", "127.0.0.1")):
            return url
    return ""


def photo_key(kind: str, source: str) -> str:
    return hashlib.sha256(f"agar-feed-v1:{kind}:{source}".encode()).hexdigest()


def make_copy(raw: bytes, kind: str) -> bytes:
    """A small JPEG copy; blurred beyond recognition when ``kind`` is 'blurred'."""
    with Image.open(io.BytesIO(raw)) as img:
        img = img.convert("RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        if kind == "blurred":
            w, h = img.size
            small_h = max(1, round(h * PIXELS_ACROSS / w))
            img = img.resize((PIXELS_ACROSS, small_h), Image.Resampling.BILINEAR)
            img = img.resize((w, h), Image.Resampling.BILINEAR)
            img = img.filter(ImageFilter.GaussianBlur(radius=max(w, h) / 40))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=80, optimize=True)
        return out.getvalue()


async def _download(bot: Any, source: str) -> Optional[bytes]:
    if source.startswith(("http://", "https://")):
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(source)
            resp.raise_for_status()
            return resp.content if 0 < len(resp.content) <= MAX_DOWNLOAD else None
    buf = io.BytesIO()
    await bot.download(source, destination=buf)
    data = buf.getvalue()
    return data if 0 < len(data) <= MAX_DOWNLOAD else None


async def feed_photo_url(bot: Any, api: Any, profile: dict[str, Any]) -> str:
    """Web address of this person's photo copy for the page ('' if not possible)."""
    source = photo_source(profile)
    if not source:
        return ""
    kind = photo_kind(profile)
    key = photo_key(kind, source)
    if key in _cache:
        return _cache[key]
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        if key in _cache:
            return _cache[key]
        owner = str(profile.get("userId") or profile.get("user_id") or "")
        url = await api.feed_photo(key, kind, owner_id=owner)
        if not isinstance(url, str) or not url.startswith("https://"):
            url = ""
        if not url:
            raw = await _download(bot, source)
            if not raw:
                return ""
            copy = await asyncio.to_thread(make_copy, raw, kind)
            url = await api.feed_photo(
                key, kind, owner_id=owner, image_base64=base64.b64encode(copy).decode()
            )
        if not isinstance(url, str) or not url.startswith("https://"):
            return ""
        _cache[key] = url
        return url


async def add_feed_photos(bot: Any, api: Any, profiles: list[dict[str, Any]], *, wait: float) -> None:
    """Set ``feedPhotoUrl`` / ``feedPhotoBlurred`` on each profile, waiting at most ``wait`` s.

    Photos still being made when time runs out keep going, so the next page update has them.
    """
    if bot is None or api is None or not profiles:
        return

    async def one(prof: dict[str, Any]) -> None:
        try:
            url = await feed_photo_url(bot, api, prof)
        except Exception as exc:
            logger.debug("Explore photo copy failed: %s", exc)
            return
        if url:
            prof["feedPhotoUrl"] = url
            prof["feedPhotoBlurred"] = photo_kind(prof) == "blurred"

    tasks = [asyncio.create_task(one(p)) for p in profiles[:30]]
    for task in tasks:
        _running.add(task)
        task.add_done_callback(_running.discard)
    await asyncio.wait(tasks, timeout=wait)
