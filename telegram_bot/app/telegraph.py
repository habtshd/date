"""Telegraph Instant View article generator for profile photo packs & stories."""

from __future__ import annotations

import re
import secrets
from typing import Any, Optional

import httpx

from .constants import RELATIONSHIP_GOALS


class TelegraphService:
    """Creates rich Telegraph Instant View pages with photo galleries and bios."""

    def __init__(self) -> None:
        self._access_token: Optional[str] = None
        self._page_cache: dict[str, str] = {}
        self._feed_paths: dict[str, str] = {}  # viewer -> their Explore page path (edited in place)

    async def _ensure_account(self, client: httpx.AsyncClient) -> Optional[str]:
        if self._access_token:
            return self._access_token
        try:
            resp = await client.post(
                "https://api.telegra.ph/createAccount",
                json={
                    "short_name": "Agar",
                    "author_name": "Agar Ethiopia",
                },
            )
            data = resp.json()
            if data.get("ok"):
                self._access_token = data["result"]["access_token"]
                return self._access_token
        except Exception:
            return None
        return None

    async def create_profile_article(self, profile: dict[str, Any]) -> Optional[str]:
        """Publish a Telegraph Instant View article containing all profile photos & bio."""
        uid = str(profile.get("userId") or profile.get("id") or "")
        if uid and uid in self._page_cache:
            return self._page_cache[uid]

        name = str(profile.get("firstName") or "Member")
        age = profile.get("age")
        city = str(profile.get("city") or "Ethiopia")
        goal_raw = str(profile.get("relationshipGoal") or "")
        goal = RELATIONSHIP_GOALS.get(goal_raw.upper(), goal_raw.replace("_", " ").title())
        bio = str(profile.get("bio") or "")
        interests = profile.get("interests") or []
        photos = profile.get("photos") or []

        nodes: list[dict[str, Any]] = []
        for ph in photos:
            url = ph.get("url") if isinstance(ph, dict) else str(ph)
            if url and str(url).startswith(("http://", "https://")) and "localhost" not in str(url):
                nodes.append(
                    {
                        "tag": "figure",
                        "children": [
                            {"tag": "img", "attrs": {"src": str(url)}},
                            {"tag": "figcaption", "children": [f"{name} • {city}"]},
                        ],
                    }
                )

        meta_parts = [f"📍 {city}"]
        if goal:
            meta_parts.append(f"🎯 {goal}")
        if profile.get("isVerified") or profile.get("faydaVerified"):
            meta_parts.append("✅ Fayda Verified 🇪🇹")
        nodes.append({"tag": "p", "children": [{"tag": "strong", "children": ["  •  ".join(meta_parts)]}]})

        if bio:
            nodes.append({"tag": "blockquote", "children": [bio]})

        if interests:
            labels = [
                str(i.get("name") if isinstance(i, dict) else i)
                for i in interests
            ]
            nodes.append(
                {
                    "tag": "ul",
                    "children": [{"tag": "li", "children": [lbl]} for lbl in labels],
                }
            )

        title = f"{name}{f', {age}' if age else ''} — {city}"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                token = await self._ensure_account(client)
                if not token:
                    return None
                resp = await client.post(
                    "https://api.telegra.ph/createPage",
                    json={
                        "access_token": token,
                        "title": title,
                        "author_name": "Agar 🇪🇹",
                        "content": nodes,
                        "return_content": False,
                    },
                )
                data = resp.json()
                if data.get("ok"):
                    url = str(data["result"]["url"])
                    if uid:
                        self._page_cache[uid] = url
                    return url
        except Exception:
            return None
        return None

    async def publish_feed_page(
        self,
        viewer_key: str,
        profiles: list[dict[str, Any]],
        *,
        bot_username: str,
        lang: str = "en",
        existing_url: Optional[str] = None,
    ) -> Optional[str]:
        """Publish the whole Explore feed as one Instant View page; returns its URL.

        Each viewer gets one page that is edited in place, so the URL stays the same.
        ``existing_url`` (saved in the session) lets that work across bot restarts.
        """
        base_title = "አጋር ፈልግ — Agar" if lang == "am" else "Explore — Agar"
        nodes = build_feed_nodes(profiles, bot_username, lang)
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                token = await self._ensure_account(client)
                if not token:
                    return None
                payload = {
                    "access_token": token,
                    "title": f"{base_title} {secrets.token_hex(4)}",
                    "author_name": "Agar 🇪🇹",
                    "content": nodes,
                    "return_content": False,
                }
                path = self._feed_paths.get(viewer_key)
                if not path and existing_url and existing_url.startswith("https://telegra.ph/"):
                    path = existing_url[len("https://telegra.ph/"):].strip("/")
                if path and not _UNGUESSABLE_PATH.search(path):
                    path = None  # old guessable address (Explore-Agar-12-19-2): make a new page
                if path:
                    resp = await client.post(f"https://api.telegra.ph/editPage/{path}", json=payload)
                    data = resp.json()
                    if data.get("ok"):
                        self._feed_paths[viewer_key] = path
                        return str(data["result"]["url"])
                resp = await client.post("https://api.telegra.ph/createPage", json=payload)
                data = resp.json()
                if data.get("ok"):
                    self._feed_paths[viewer_key] = str(data["result"]["path"])
                    return str(data["result"]["url"])
        except Exception:
            return None
        return None

    async def publish_posts_page(
        self,
        viewer_key: str,
        posts: list[dict[str, Any]],
        *,
        lang: str = "en",
    ) -> Optional[str]:
        """Publish community Posts & Ideas as one Telegraph Instant View page."""
        am = lang == "am"
        title = "ልጥፎችና ሀሳቦች — አጋር" if am else "Posts & Ideas — Agar"
        nodes: list[dict[str, Any]] = [
            {
                "tag": "p",
                "children": [
                    "የአጋር አባላት ሀሳቦችና የቀጠሮ ሀሳቦች።"
                    if am
                    else "Ideas, thoughts, and date plans shared by Agar members."
                ],
            }
        ]
        for post in posts[:30]:
            author = str(post.get("authorName") or post.get("author") or ("አባል" if am else "Member"))
            cat = str(post.get("category") or "")
            content = str(post.get("content") or "").strip()
            likes = int(post.get("likesCount") or 0)
            img = str(post.get("imageUrl") or "").strip()

            nodes.append({"tag": "hr"})
            header = f"{author}" + (f"  •  {cat}" if cat else "")
            nodes.append({"tag": "h3", "children": [header]})
            if img.startswith(("http://", "https://")) and not any(h in img for h in ("localhost", "127.0.0.1")):
                nodes.append({"tag": "figure", "children": [{"tag": "img", "attrs": {"src": img}}]})
            if content:
                nodes.append({"tag": "blockquote", "children": [content[:800]]})
            nodes.append({"tag": "p", "children": [{"tag": "em", "children": [f"❤️ {likes}"]}]})
        if len(nodes) == 1:
            nodes.append({"tag": "p", "children": ["ገና ምንም ልጥፍ የለም።" if am else "No posts yet."]})

        cache_key = f"posts:{viewer_key}:{lang}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                token = await self._ensure_account(client)
                if not token:
                    return None
                payload = {
                    "access_token": token,
                    "title": f"{title} {secrets.token_hex(3)}",
                    "author_name": "Agar 🇪🇹",
                    "content": nodes,
                    "return_content": False,
                }
                path = self._feed_paths.get(cache_key)
                if path:
                    resp = await client.post(f"https://api.telegra.ph/editPage/{path}", json=payload)
                    data = resp.json()
                    if data.get("ok"):
                        return str(data["result"]["url"])
                resp = await client.post("https://api.telegra.ph/createPage", json=payload)
                data = resp.json()
                if data.get("ok"):
                    self._feed_paths[cache_key] = str(data["result"]["path"])
                    return str(data["result"]["url"])
        except Exception:
            return None
        return None


# Feed page paths end in an 8-character random code before the date: "...-1a2b3c4d-12-19".
_UNGUESSABLE_PATH = re.compile(r"(^|-)[0-9a-f]{8}-\d{2}-\d{2}(-\d+)?$")


def _public_photo_url(profile: dict[str, Any]) -> str:
    """A photo URL for the public page — only for photos their owner set to public.

    The page is an open web page, so a private photo shared with this viewer must never
    appear on it, even though the viewer may see it inside the bot.
    """
    if str(profile.get("photoVisibility") or "").upper() != "PUBLIC":
        return ""
    if profile.get("isPrivatePhoto") or profile.get("is_private_photo"):
        return ""
    candidates = [profile.get("photo_url"), profile.get("photoUrl")]
    for ph in profile.get("photos") or []:
        candidates.append(ph.get("url") if isinstance(ph, dict) else ph)
    for url in candidates:
        url = str(url or "").strip()
        if url.startswith(("http://", "https://")) and not any(h in url for h in ("localhost", "127.0.0.1")):
            return url
    return ""


def build_feed_nodes(profiles: list[dict[str, Any]], bot_username: str, lang: str = "en") -> list[dict[str, Any]]:
    """Telegraph content for the whole Explore feed: one section per person."""
    am = lang == "am"
    nodes: list[dict[str, Any]] = [
        {
            "tag": "p",
            "children": [
                "በፋይዳ የተረጋገጡ አባላት። ፍላጎት ለመላክ ከታች ያለውን ሊንክ ይጫኑ። ክፍያ የሚጠየቀው ሲቀበሉ ብቻ ነው።"
                if am
                else "Fayda-verified members. Tap “Send Interest” under anyone you like — "
                "it's free, and payment is only asked if they accept."
            ],
        }
    ]
    for prof in profiles[:30]:
        uid = str(prof.get("userId") or prof.get("user_id") or "")
        name = str(prof.get("firstName") or prof.get("name") or "Member")
        age = prof.get("age")
        city = str(prof.get("city") or prof.get("location") or "")
        goal_raw = str(prof.get("relationshipGoal") or prof.get("goal") or "")
        goal = RELATIONSHIP_GOALS.get(goal_raw.upper(), goal_raw.replace("_", " ").title()) if goal_raw else ""

        nodes.append({"tag": "hr"})
        nodes.append({"tag": "h3", "children": [f"{name}{f', {age}' if age else ''}"]})
        photo = str(prof.get("feedPhotoUrl") or "") or _public_photo_url(prof)
        if photo and prof.get("feedPhotoBlurred"):
            # Private photo: a blurred copy, the clear one stays inside the bot.
            caption = "🔒 የግል ፎቶ — በቦቱ ውስጥ ፈቃድ ይጠይቁ" if am else "🔒 Private photo — ask in the bot to see it"
            nodes.append(
                {
                    "tag": "figure",
                    "children": [
                        {"tag": "img", "attrs": {"src": photo}},
                        {"tag": "figcaption", "children": [caption]},
                    ],
                }
            )
        elif photo:
            nodes.append({"tag": "figure", "children": [{"tag": "img", "attrs": {"src": photo}}]})
        else:
            nodes.append({"tag": "p", "children": [{"tag": "em", "children": ["🔒 Photo is visible in the bot" if not am else "🔒 ፎቶውን በቦቱ ውስጥ ይመልከቱ"]}]})

        meta = [part for part in (f"📍 {city}" if city else "", f"🎯 {goal}" if goal else "") if part]
        if prof.get("isVerified") or prof.get("is_verified"):
            meta.append("✅ Fayda Verified")
        if meta:
            nodes.append({"tag": "p", "children": [{"tag": "strong", "children": ["  •  ".join(meta)]}]})
        if prof.get("bio"):
            nodes.append({"tag": "blockquote", "children": [str(prof["bio"])[:400]]})
        if uid and bot_username:
            nodes.append(
                {
                    "tag": "p",
                    "children": [
                        {
                            "tag": "a",
                            "attrs": {"href": f"https://t.me/{bot_username}?start=interest_{uid}"},
                            "children": ["💖 ፍላጎት ላክ" if am else "💖 Send Interest"],
                        }
                    ],
                }
            )
    if len(nodes) == 1:
        nodes.append({"tag": "p", "children": ["No profiles right now. Check back soon!" if not am else "በአሁኑ ጊዜ ምንም መገለጫ የለም።"]})
    return nodes
