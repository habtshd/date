"""Telegraph Instant View article generator for profile photo packs & stories."""

from __future__ import annotations

from html import escape
from typing import Any, Optional

import httpx

from .constants import RELATIONSHIP_GOALS


class TelegraphService:
    """Creates rich Telegraph Instant View pages with photo galleries and bios."""

    def __init__(self) -> None:
        self._access_token: Optional[str] = None
        self._page_cache: dict[str, str] = {}

    async def _ensure_account(self, client: httpx.AsyncClient) -> Optional[str]:
        if self._access_token:
            return self._access_token
        try:
            resp = await client.post(
                "https://api.telegra.ph/createAccount",
                json={
                    "short_name": "SovereignDate",
                    "author_name": "Sovereign Date Ethiopia",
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
                        "author_name": "Sovereign Date 🇪🇹",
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
