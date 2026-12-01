"""Minimal async HTTP client for the Agar flowchart backend API."""

from __future__ import annotations

import base64
import logging
from typing import Any, Optional

import httpx

from .constants import TOP_LIMIT
from .matching import find_top_matches, get_explore_profiles
from .storage import SessionStore, UserSession

logger = logging.getLogger(__name__)


class BackendApiClient:
    """Syncs Agar flowchart state with the backend API, with graceful local fallback."""

    def __init__(
        self,
        base_url: str,
        session_store: SessionStore,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        timeout: float = 10.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.session_store = session_store
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
        )

    async def close(self) -> None:
        await self.client.aclose()

    def _headers(self, session: UserSession) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer token-{session.user_id}",
            "X-Telegram-Id": str(session.telegram_id),
        }

    async def _request(
        self,
        method: str,
        path: str,
        session: UserSession,
        *,
        json_body: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        try:
            resp = await self.client.request(
                method=method,
                url=path,
                headers=self._headers(session),
                json=json_body,
                params=params,
            )
            if resp.status_code >= 400:
                logger.warning("Backend %s %s returned %s", method, path, resp.status_code)
                return None
            return resp.json() if resp.content else {"success": True}
        except Exception as exc:
            logger.debug("Backend %s %s unavailable (using local store): %s", method, path, exc)
            return None

    async def sync_user(self, session: UserSession) -> None:
        await self._request(
            "POST",
            "/users/sync",
            session,
            json_body={
                "userId": session.user_id,
                "telegramId": str(session.telegram_id),
                "language": session.language,
                "state": session.state,
                "isVerified": session.is_verified,
                "termsAccepted": session.terms_accepted,
            },
        )

    async def upload_verification_photo(
        self,
        session: UserSession,
        image_bytes: bytes,
        file_id: str,
        mime_type: str = "image/jpeg",
    ) -> str:
        """Upload verification photo to backend (S3) and mark user verified."""
        b64 = base64.b64encode(image_bytes).decode("ascii")
        data = await self._request(
            "POST",
            "/verify",
            session,
            json_body={
                "telegramId": str(session.telegram_id),
                "photoFileId": file_id,
                "mimeType": mime_type,
                "base64Data": b64,
            },
        )
        photo_url = str((data or {}).get("photoUrl") or "")
        session.mark_verified(file_id=file_id, photo_url=photo_url)
        await self.session_store.save(session)
        return photo_url

    async def save_profile(self, session: UserSession) -> None:
        await self._request(
            "PUT",
            "/profile",
            session,
            json_body={
                "telegramId": str(session.telegram_id),
                "state": session.state,
                "termsAccepted": session.terms_accepted,
                "profile": session.profile,
            },
        )

    async def save_preferences(self, session: UserSession) -> None:
        await self._request(
            "PUT",
            "/preferences",
            session,
            json_body={
                "telegramId": str(session.telegram_id),
                "preferences": session.preferences,
            },
        )

    async def accept_terms(self, session: UserSession) -> None:
        session.terms_accepted = True
        await self.session_store.save(session)
        await self._request(
            "POST",
            "/terms/accept",
            session,
            json_body={"telegramId": str(session.telegram_id)},
        )

    async def get_explore(
        self, session: UserSession, *, limit: int | None = None
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {}
        if limit is not None:
            params["limit"] = limit
        data = await self._request("GET", "/explore", session, params=params)
        if data and isinstance(data.get("profiles"), list):
            return list(data["profiles"])

        all_sessions = await self.session_store.list_all()
        candidates = [s.to_candidate_dict() for s in all_sessions]
        return get_explore_profiles(
            session.user_id,
            candidates,
            viewer_is_verified=session.is_verified,
            limit=limit,
        )

    async def get_matches(
        self, session: UserSession, *, limit: int = TOP_LIMIT
    ) -> list[dict[str, Any]]:
        data = await self._request("GET", "/matches", session, params={"limit": limit})
        if data and isinstance(data.get("matches"), list):
            return list(data["matches"])

        all_sessions = await self.session_store.list_all()
        candidates = [s.to_candidate_dict() for s in all_sessions]
        return find_top_matches(
            session.user_id,
            session.profile,
            session.preferences,
            candidates,
            viewer_is_verified=session.is_verified,
            limit=limit,
        )
