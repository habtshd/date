"""Async HTTP client wrapping the Ethiopian Dating Platform backend API."""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from .constants import DEFAULT_INTERESTS, OFFICIAL_PAYMENT_ACCOUNTS
from .storage import SessionStore, UserSession

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """Structured API error surfaced to bot handlers."""

    def __init__(
        self,
        message: str,
        status_code: int = 500,
        code: str = "API_ERROR",
        payload: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.payload = payload or {}

    @property
    def is_unauthorized(self) -> bool:
        return self.status_code == 401

    @property
    def is_payment_required(self) -> bool:
        return self.status_code == 402 or self.code == "PAYMENT_REQUIRED"

    @property
    def is_verification_required(self) -> bool:
        return self.status_code == 403 and "VERIF" in self.code.upper()


class BackendApiClient:
    """Typed async client for all backend endpoints used by the Telegram bot."""

    def __init__(
        self,
        base_url: str,
        session_store: SessionStore,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        timeout: float = 20.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.session_store = session_store
        parsed = urlparse(self.base_url)
        is_local = (parsed.hostname or "").lower() in {"127.0.0.1", "localhost", "::1"}
        connect_timeout = 0.5 if is_local else 2.0
        effective_timeout = (
            httpx.Timeout(timeout, connect=connect_timeout)
            if isinstance(timeout, (int, float))
            else timeout
        )
        self._offline_until: float = 0.0
        self._offline_cooldown_sec: float = 2.0 if is_local else 15.0
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=effective_timeout,
            transport=transport,
        )

    def reset_circuit(self) -> None:
        """Clear offline cooldown immediately (e.g. after local backend startup)."""
        self._offline_until = 0.0

    async def close(self) -> None:
        await self.client.aclose()

    async def _send_raw(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """Execute an HTTP request with fast-fail offline circuit breaker."""
        now = time.monotonic()
        if now < self._offline_until:
            raise ApiError(
                f"Backend service temporarily paused ({self.base_url}).",
                status_code=503,
                code="BACKEND_UNAVAILABLE",
            )
        try:
            resp = await self.client.request(method=method, url=url, **kwargs)
            self._offline_until = 0.0
            return resp
        except httpx.RequestError as exc:
            target_url = str(exc.request.url) if exc.request is not None else f"{self.base_url}{url}"
            if now >= self._offline_until:
                logger.warning("HTTP request failed for %s %s: %s", method, target_url, exc)
            self._offline_until = now + self._offline_cooldown_sec
            raise ApiError(
                f"Cannot reach backend service ({target_url}). Please ensure the server is running and try again.",
                status_code=503,
                code="BACKEND_UNAVAILABLE",
            ) from exc

    async def _request(
        self,
        method: str,
        path: str,
        *,
        session: Optional[UserSession] = None,
        json_body: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, Any]] = None,
        retry_on_401: bool = True,
    ) -> dict[str, Any]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if session and session.access_token:
            headers["Authorization"] = f"Bearer {session.access_token}"
        # Only sent to our backend (never to presigned storage URLs).
        bot_secret = os.environ.get("BOT_API_SECRET", "")
        if bot_secret:
            headers["X-Bot-Secret"] = bot_secret

        response = await self._send_raw(
            method,
            path,
            headers=headers,
            json=json_body,
            params=params,
        )

        if response.status_code == 401 and retry_on_401 and session and (session.refresh_token or session.telegram_id):
            refreshed = await self._try_refresh(session)
            if refreshed:
                return await self._request(
                    method,
                    path,
                    session=session,
                    json_body=json_body,
                    params=params,
                    retry_on_401=False,
                )

        if response.status_code >= 400:
            try:
                data = response.json()
            except Exception:
                data = {}
            msg = (
                data.get("message")
                or data.get("error")
                or f"Request failed ({response.status_code})"
            )
            code = str(data.get("error") or data.get("code") or f"HTTP_{response.status_code}")
            raise ApiError(msg, status_code=response.status_code, code=code, payload=data)

        if not response.content:
            return {"success": True}
        data = response.json()
        if isinstance(data, list):
            return {"items": data}
        return data

    async def _try_refresh(self, session: UserSession) -> bool:
        try:
            resp = await self.client.post(
                "/auth/refresh",
                json={"refreshToken": session.refresh_token},
            )
            if resp.status_code >= 400:
                return await self._relogin_with_telegram(session)
            data = resp.json()
            new_access = data.get("accessToken") or ""
            new_refresh = data.get("refreshToken") or session.refresh_token
            if not new_access:
                return False
            session.access_token = new_access
            session.refresh_token = new_refresh
            await self.session_store.save(session)
            return True
        except Exception:
            return await self._relogin_with_telegram(session)

    async def _relogin_with_telegram(self, session: UserSession) -> bool:
        """Get a fresh signed token when the stored one is rejected (e.g. old unsigned tokens)."""
        if not session.telegram_id:
            return False
        old_token = session.access_token
        try:
            await self.telegram_init(session, telegram_user_id=session.telegram_id)
        except Exception as exc:
            logger.warning("re-login for %s failed: %s", session.telegram_id, exc)
            return False
        return bool(session.access_token and session.access_token != old_token)

    # ------------------------------------------------------------------
    # Auth
    # ------------------------------------------------------------------
    async def telegram_init(
        self,
        session: UserSession,
        telegram_user_id: int | str,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
        language: Optional[str] = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"telegramUserId": str(telegram_user_id)}
        if username is not None:
            payload["username"] = username
        if first_name is not None:
            payload["firstName"] = first_name
        if language is not None:
            payload["language"] = language
        data = await self._request(
            "POST",
            "/auth/telegram-init",
            json_body=payload,
            retry_on_401=False,
        )
        user_data = data.get("user") if isinstance(data.get("user"), dict) else data
        session.access_token = str(data.get("accessToken") or session.access_token or "")
        session.refresh_token = str(data.get("refreshToken") or session.refresh_token or "")
        session.user_id = str(user_data.get("id") or session.user_id)
        session.phone_number = str(user_data.get("phoneNumber") or session.phone_number)
        if user_data.get("isVerified") or str(user_data.get("verificationStatus") or "").upper() == "VERIFIED":
            session.verification_status = "VERIFIED"
            if session.user_state == "new":
                session.user_state = "verified"
        if user_data.get("hasProfile"):
            session.has_profile = True
        if user_data.get("photoVisibility") in ("PUBLIC", "PRIVATE") and not session.photo_visibility:
            session.photo_visibility = str(user_data["photoVisibility"])
        fayda_gender = str(
            user_data.get("faydaGender")
            or (user_data.get("faydaProfile") or {}).get("gender")
            or ""
        ).upper()
        if fayda_gender in ("MALE", "FEMALE"):
            session.fayda_gender = fayda_gender
            if session.portal != "ADMIN":
                session.portal = "MEN" if fayda_gender == "MALE" else "WOMEN"

        prof = data.get("profile") if isinstance(data.get("profile"), dict) else None
        if prof:
            draft = dict(session.profile_draft or {})
            field_map = {
                "name": prof.get("name") or prof.get("firstName") or prof.get("fullName"),
                "age": prof.get("age"),
                "gender": prof.get("gender"),
                "religion": prof.get("religion"),
                "work_status": prof.get("workStatus") or prof.get("work_status"),
                "work": prof.get("work") or prof.get("jobName"),
                "salary": prof.get("salary"),
                "location": prof.get("location") or prof.get("city"),
                "skin": prof.get("skin"),
                "height": prof.get("height"),
                "body": prof.get("body"),
                "goal": prof.get("goal") or prof.get("relationshipGoal"),
                "bio": prof.get("bio"),
            }
            for k, v in field_map.items():
                if v not in (None, "") and k not in draft:
                    draft[k] = v
            if prof.get("faydaLocked") or prof.get("fayda_locked"):
                draft["fayda_locked"] = True
            session.profile_draft = draft

            if not session.photo_file_id and (prof.get("photoFileId") or prof.get("photo_file_id")):
                session.photo_file_id = str(prof.get("photoFileId") or prof.get("photo_file_id"))
            primary_photo = prof.get("primaryPhoto") if isinstance(prof.get("primaryPhoto"), dict) else {}
            if not session.photo_url and (prof.get("photoUrl") or prof.get("photo_url") or primary_photo.get("url")):
                session.photo_url = str(prof.get("photoUrl") or prof.get("photo_url") or primary_photo.get("url"))
            if prof.get("photoVisibility") in ("PUBLIC", "PRIVATE"):
                session.photo_visibility = str(prof["photoVisibility"])
            if prof.get("termsAccepted"):
                session.terms_accepted = True
            if prof.get("state") == "profile_complete" or prof.get("termsAccepted"):
                session.user_state = "profile_complete"
            if prof.get("language"):
                session.language = str(prof["language"])

        prefs = data.get("preferences") if isinstance(data.get("preferences"), dict) else None
        if prefs and not session.preferences_draft:
            session.preferences_draft = {
                "age_pref": prefs.get("age_pref") or prefs.get("agePref") or "Any",
                "physical": list(prefs.get("physical") or []),
                "work_money": list(prefs.get("work_money") or prefs.get("workMoney") or []),
                "locations": list(prefs.get("locations") or []),
                "goals": list(prefs.get("goals") or []),
                "religions": list(prefs.get("religions") or []),
                "sensitive_enabled": bool(prefs.get("sensitive_enabled", prefs.get("sensitiveEnabled", False))),
                "sensitive": list(prefs.get("sensitive") or []),
            }
        await self.session_store.save(session)
        return data

    async def send_otp(self, phone_number: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/auth/send-otp",
            json_body={"phoneNumber": phone_number},
        )

    async def verify_otp(
        self,
        session: UserSession,
        phone_number: str,
        code: str,
        telegram_user_id: Optional[int | str] = None,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
    ) -> UserSession:
        payload: dict[str, Any] = {"phoneNumber": phone_number, "code": code}
        if telegram_user_id is not None:
            payload["telegramUserId"] = str(telegram_user_id)
        if username is not None:
            payload["username"] = username
        if first_name is not None:
            payload["firstName"] = first_name
        data = await self._request(
            "POST",
            "/auth/verify-otp",
            json_body=payload,
            retry_on_401=False,
        )
        user_data = data.get("user") if isinstance(data.get("user"), dict) else data
        session.access_token = str(data.get("accessToken") or "")
        session.refresh_token = str(data.get("refreshToken") or "")
        session.user_id = str(user_data.get("id") or session.user_id)
        session.phone_number = str(user_data.get("phoneNumber") or phone_number)
        session.verification_status = str(
            user_data.get("verificationStatus")
            or ("VERIFIED" if user_data.get("isVerified") else "UNVERIFIED")
        )
        session.has_profile = bool(user_data.get("hasProfile", False))
        fayda_gender = str(
            user_data.get("faydaGender")
            or user_data.get("gender")
            or (user_data.get("faydaProfile") or {}).get("gender")
            or ""
        ).upper()
        if fayda_gender in ("MALE", "FEMALE"):
            session.fayda_gender = fayda_gender
            if session.portal != "ADMIN":
                session.portal = "MEN" if fayda_gender == "MALE" else "WOMEN"
        await self.session_store.save(session)
        return session

    async def verify_telegram_contact(
        self,
        session: UserSession,
        phone_number: str,
        telegram_user_id: int | str,
        username: Optional[str] = None,
        first_name: Optional[str] = None,
    ) -> UserSession:
        payload: dict[str, Any] = {
            "phoneNumber": phone_number,
            "telegramUserId": str(telegram_user_id),
            "username": username,
        }
        if first_name is not None:
            payload["firstName"] = first_name
        data = await self._request(
            "POST",
            "/auth/telegram-verify",
            json_body=payload,
            retry_on_401=False,
        )
        user_data = data.get("user") if isinstance(data.get("user"), dict) else data
        session.access_token = str(data.get("accessToken") or "")
        session.refresh_token = str(data.get("refreshToken") or "")
        session.user_id = str(user_data.get("id") or session.user_id)
        session.phone_number = str(user_data.get("phoneNumber") or phone_number)
        session.verification_status = str(
            user_data.get("verificationStatus")
            or ("VERIFIED" if user_data.get("isVerified") else "UNVERIFIED")
        )
        session.has_profile = bool(user_data.get("hasProfile", False))
        fayda_gender = str(
            user_data.get("faydaGender")
            or user_data.get("gender")
            or (user_data.get("faydaProfile") or {}).get("gender")
            or ""
        ).upper()
        if fayda_gender in ("MALE", "FEMALE"):
            session.fayda_gender = fayda_gender
            if session.portal != "ADMIN":
                session.portal = "MEN" if fayda_gender == "MALE" else "WOMEN"
        await self.session_store.save(session)
        return session

    async def get_me(self, session: UserSession) -> dict[str, Any]:
        data = await self._request("GET", "/users/me", session=session)
        user = data.get("user") if isinstance(data.get("user"), dict) else data
        if user:
            session.user_id = str(user.get("id") or session.user_id)
            session.phone_number = str(user.get("phoneNumber") or session.phone_number)
            session.verification_status = str(
                user.get("verificationStatus")
                or ("VERIFIED" if user.get("isVerified") else session.verification_status)
            )
            if "hasProfile" in user:
                session.has_profile = bool(user["hasProfile"])
            if "coins" in user:
                try:
                    session.coins = max(0, int(user.get("coins") or 0))
                except (TypeError, ValueError):
                    pass
            if "connectionCredits" in user:
                try:
                    session.connection_credits = max(0, int(user.get("connectionCredits") or 0))
                except (TypeError, ValueError):
                    pass
            fayda_gender = str(
                user.get("faydaGender")
                or user.get("gender")
                or (user.get("faydaProfile") or {}).get("gender")
                or ""
            ).upper()
            if fayda_gender in ("MALE", "FEMALE"):
                session.fayda_gender = fayda_gender
                if session.portal != "ADMIN":
                    session.portal = "MEN" if fayda_gender == "MALE" else "WOMEN"
            await self.session_store.save(session)
        return user

    async def logout(self, session: UserSession) -> None:
        try:
            await self._request("POST", "/auth/logout", session=session, retry_on_401=False)
        except Exception:
            pass
        await self.session_store.delete(session.telegram_id)

    # ------------------------------------------------------------------
    # Profile, Preferences, Interests & Photos
    # ------------------------------------------------------------------
    async def get_profile(self, session: UserSession) -> Optional[dict[str, Any]]:
        try:
            data = await self._request("GET", "/profile", session=session)
            profile = data.get("profile") if isinstance(data.get("profile"), dict) else data
            if not profile or not profile.get("firstName"):
                return None
            prof_gender = str(profile.get("gender") or "").upper()
            if session.is_verified and prof_gender in ("MALE", "FEMALE"):
                changed = session.fayda_gender != prof_gender
                session.fayda_gender = prof_gender
                if session.portal != "ADMIN":
                    new_portal = "MEN" if prof_gender == "MALE" else "WOMEN"
                    if session.portal != new_portal:
                        session.portal = new_portal
                        changed = True
                if changed:
                    await self.session_store.save(session)
            return profile
        except ApiError as exc:
            if exc.status_code == 404:
                return None
            raise

    async def save_profile(
        self,
        session: UserSession,
        payload: dict[str, Any],
        is_update: bool = False,
    ) -> dict[str, Any]:
        method = "PATCH" if is_update else "POST"
        data = await self._request(method, "/profile", session=session, json_body=payload)
        session.has_profile = True
        await self.session_store.save(session)
        return data.get("profile") if isinstance(data.get("profile"), dict) else data

    async def get_preferences(self, session: UserSession) -> dict[str, Any]:
        try:
            data = await self._request("GET", "/profile/preferences", session=session)
            prefs = data.get("preferences") if isinstance(data.get("preferences"), dict) else data
            return prefs or {}
        except ApiError:
            return {}

    async def save_preferences(
        self, session: UserSession, payload: dict[str, Any]
    ) -> dict[str, Any]:
        data = await self._request("PUT", "/profile/preferences", session=session, json_body=payload)
        return data.get("preferences") if isinstance(data.get("preferences"), dict) else data

    async def get_interests(self, session: UserSession) -> list[dict[str, str]]:
        try:
            data = await self._request("GET", "/profile/interests", session=session)
            raw = data.get("interests") or data.get("items") or []
            parsed = [
                {"id": str(item.get("id", item)), "name": str(item.get("name", item))}
                if isinstance(item, dict)
                else {"id": str(item), "name": str(item)}
                for item in raw
            ]
            if parsed:
                return parsed
        except Exception:
            pass
        return DEFAULT_INTERESTS

    async def set_interests(self, session: UserSession, interest_ids: list[str]) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/profile/interests",
            session=session,
            json_body={"interestIds": interest_ids},
        )

    async def upload_photo(
        self,
        session: UserSession,
        image_bytes: bytes,
        mime_type: str = "image/jpeg",
        is_primary: bool = True,
    ) -> dict[str, Any]:
        meta = await self._request(
            "POST",
            "/profile/photos/upload-url",
            session=session,
            json_body={"mimeType": mime_type},
        )
        upload_url = str(meta.get("uploadUrl") or "")
        storage_key = str(meta.get("storageKey") or "")
        if upload_url:
            put_headers = {"Content-Type": mime_type}
            # The backend's own fallback upload route needs the user's login; presigned S3 URLs don't.
            if "/upload/" in upload_url and session.access_token:
                put_headers["Authorization"] = f"Bearer {session.access_token}"
            put_resp = await self._send_raw(
                "PUT",
                upload_url,
                content=image_bytes,
                headers=put_headers,
            )
            if put_resp.status_code >= 400:
                raise ApiError(
                    f"Photo upload to object storage failed ({put_resp.status_code})",
                    status_code=put_resp.status_code,
                    code="UPLOAD_FAILED",
                )
        completed = await self._request(
            "POST",
            "/profile/photos/complete",
            session=session,
            json_body={
                "storageKey": storage_key,
                "isPrimary": is_primary,
                "mimeType": mime_type,
                "sizeBytes": len(image_bytes),
            },
        )
        return completed.get("photo") if isinstance(completed.get("photo"), dict) else completed

    async def delete_photo(self, session: UserSession, photo_id: str) -> None:
        await self._request("DELETE", f"/profile/photos/{photo_id}", session=session)

    async def set_primary_photo(self, session: UserSession, photo_id: str) -> None:
        await self._request("PATCH", f"/profile/photos/{photo_id}/primary", session=session)

    # ------------------------------------------------------------------
    # Identity Verification (Fayda)
    # ------------------------------------------------------------------
    async def start_verification(
        self,
        session: UserSession,
        provider: str = "FAYDA",
        fayda_id_number: Optional[str] = None,
        extracted_data: Optional[dict[str, Any]] = None,
        card_file_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Send card details to the backend. New ones wait for an admin (``reviewPending``)."""
        body: dict[str, Any] = {"provider": provider}
        if card_file_id:
            body["cardFileId"] = card_file_id
        if fayda_id_number:
            body["faydaIdNumber"] = fayda_id_number
        if extracted_data:
            body["extractedData"] = extracted_data
        data = await self._request(
            "POST",
            "/verification/start",
            session=session,
            json_body=body,
        )
        status = str(data.get("status") or ("VERIFIED" if data.get("isVerified") else "PENDING"))
        session.verification_status = status
        fayda_gender = "" if data.get("reviewPending") else str(
            data.get("faydaGender")
            or (extracted_data or {}).get("gender")
            or (data.get("extractedData") or {}).get("gender")
            or ""
        ).upper()
        if fayda_gender in ("MALE", "FEMALE"):
            session.fayda_gender = fayda_gender
            if session.portal != "ADMIN":
                session.portal = "MEN" if fayda_gender == "MALE" else "WOMEN"
        await self.session_store.save(session)
        return data

    async def verify_with_photo(
        self,
        session: UserSession,
        *,
        photo_file_id: str = "",
        photo_url: str = "",
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "provider": "PHOTO",
            "photoFileId": photo_file_id,
            "photoUrl": photo_url,
        }
        data = await self._request(
            "POST",
            "/verification/start",
            session=session,
            json_body=body,
        )
        # The backend decides: a photo alone doesn't verify anyone new.
        session.verification_status = str(data.get("status") or "UNVERIFIED")
        if session.is_verified and session.user_state == "new":
            session.user_state = "verified"
        if photo_file_id:
            session.photo_file_id = photo_file_id
        if photo_url:
            session.photo_url = photo_url
        await self.session_store.save(session)
        return data

    async def get_verification_status(self, session: UserSession) -> dict[str, Any]:
        data = await self._request("GET", "/verification/status", session=session)
        status = str(data.get("status") or ("VERIFIED" if data.get("isVerified") else "UNVERIFIED"))
        session.verification_status = status
        await self.session_store.save(session)
        return data

    # ------------------------------------------------------------------
    # Discovery, Likes & Passes
    # ------------------------------------------------------------------
    async def get_discovery(
        self,
        session: UserSession,
        preview_only: bool = False,
        preferred_gender: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        endpoint = "/discovery/preview" if preview_only else "/discovery"
        params = {"preferredGender": preferred_gender} if preferred_gender else None
        data = await self._request("GET", endpoint, session=session, params=params)
        return list(data.get("profiles") or [])

    async def like_user(self, session: UserSession, target_user_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/likes/{target_user_id}", session=session)

    async def pass_user(self, session: UserSession, target_user_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/passes/{target_user_id}", session=session)

    # ------------------------------------------------------------------
    # Matches, Conversations & Messages
    # ------------------------------------------------------------------
    async def get_matches(self, session: UserSession) -> list[dict[str, Any]]:
        data = await self._request("GET", "/matches", session=session)
        return list(data.get("matches") or [])

    async def get_top5_matches(self, session: UserSession) -> list[dict[str, Any]]:
        data = await self._request("GET", "/matches/top5", session=session)
        return list(data.get("matches") or data.get("items") or [])

    async def unmatch(self, session: UserSession, match_id: str) -> None:
        await self._request("DELETE", f"/matches/{match_id}", session=session)

    async def get_conversations(self, session: UserSession) -> list[dict[str, Any]]:
        data = await self._request("GET", "/conversations", session=session)
        return list(data.get("conversations") or [])

    async def get_conversation(
        self, session: UserSession, conversation_id: str
    ) -> dict[str, Any]:
        data = await self._request("GET", f"/conversations/{conversation_id}", session=session)
        if isinstance(data.get("conversation"), dict):
            return data["conversation"]
        return data

    async def get_messages(
        self, session: UserSession, conversation_id: str
    ) -> list[dict[str, Any]]:
        data = await self._request(
            "GET", f"/conversations/{conversation_id}/messages", session=session
        )
        return list(data.get("messages") or [])

    async def send_message(
        self, session: UserSession, conversation_id: str, text: str
    ) -> dict[str, Any]:
        data = await self._request(
            "POST",
            f"/conversations/{conversation_id}/messages",
            session=session,
            json_body={"content": text, "text": text},
        )
        if isinstance(data.get("message"), dict):
            return data["message"]
        return data

    # ------------------------------------------------------------------
    # Payments (Chapa, Telebirr, CBE Birr, Manual Bank Transfer)
    # ------------------------------------------------------------------
    async def get_payment_accounts(self, session: UserSession) -> dict[str, Any]:
        try:
            return await self._request("GET", "/payments/accounts", session=session)
        except ApiError:
            return {
                "amount": 150.0,
                "currency": "ETB",
                "accounts": [dict(acc) for acc in OFFICIAL_PAYMENT_ACCOUNTS],
            }

    async def create_payment(
        self,
        session: UserSession,
        conversation_id: str,
        provider: str,
        phone_number: Optional[str] = None,
        transaction_ref: Optional[str] = None,
        amount: float = 150.0,
        receipt_bank: Optional[str] = None,
        receipt_url: Optional[str] = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "conversationId": conversation_id,
            "provider": provider.upper(),
            "amount": amount,
        }
        if phone_number:
            body["phoneNumber"] = phone_number
        if transaction_ref:
            body["transactionRef"] = transaction_ref
        if receipt_bank:
            body["receiptBank"] = receipt_bank
        if receipt_url:
            body["receiptUrl"] = receipt_url
        return await self._request("POST", "/payments/create", session=session, json_body=body)

    # ------------------------------------------------------------------
    # Community Posts / Ideas
    # ------------------------------------------------------------------
    async def get_posts(self, session: UserSession) -> list[dict[str, Any]]:
        data = await self._request("GET", "/posts", session=session)
        return list(data.get("posts") or [])

    async def create_post(
        self,
        session: UserSession,
        content: str,
        category: str,
        image_url: Optional[str] = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"content": content, "category": category}
        if image_url:
            body["imageUrl"] = image_url
        data = await self._request("POST", "/posts", session=session, json_body=body)
        return data.get("post") if isinstance(data.get("post"), dict) else data

    async def like_post(self, session: UserSession, post_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/posts/{post_id}/like", session=session)

    # ------------------------------------------------------------------
    # Safety (Blocks & Reports) & Notifications
    # ------------------------------------------------------------------
    async def get_blocked_users(self, session: UserSession) -> list[dict[str, Any]]:
        data = await self._request("GET", "/blocks", session=session)
        return list(data.get("blocks") or data.get("users") or [])

    async def block_user(self, session: UserSession, target_user_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/blocks/{target_user_id}", session=session)

    async def unblock_user(self, session: UserSession, target_user_id: str) -> dict[str, Any]:
        return await self._request("DELETE", f"/blocks/{target_user_id}", session=session)

    async def file_report(
        self,
        session: UserSession,
        reported_user_id: str,
        reason: str,
        description: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "reportedUserId": reported_user_id,
            "reason": reason,
        }
        if description:
            body["description"] = description
        if conversation_id:
            body["conversationId"] = conversation_id
        return await self._request("POST", "/reports", session=session, json_body=body)

    async def get_notifications(self, session: UserSession) -> list[dict[str, Any]]:
        data = await self._request("GET", "/notifications", session=session)
        return list(data.get("notifications") or [])

    async def mark_all_notifications_read(self, session: UserSession) -> None:
        await self._request("POST", "/notifications/read-all", session=session)

    # ------------------------------------------------------------------
    # Admin Portal APIs
    # ------------------------------------------------------------------
    async def _admin_request(
        self,
        method: str,
        path: str,
        session: UserSession,
        *,
        json_body: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        headers = {"Accept": "application/json"}
        if session.admin_token:
            headers["Authorization"] = f"Bearer {session.admin_token}"
        resp = await self._send_raw(method, path, headers=headers, json=json_body)
        if resp.status_code >= 400:
            try:
                data = resp.json()
            except Exception:
                data = {}
            msg = data.get("message") or data.get("error") or f"Admin request failed ({resp.status_code})"
            raise ApiError(msg, status_code=resp.status_code, code=str(data.get("error") or "ADMIN_ERROR"))
        return resp.json() if resp.content else {"success": True}

    async def admin_login(self, session: UserSession, pin_or_password: str) -> UserSession:
        data = await self._admin_request(
            "POST",
            "/admin/login",
            session,
            json_body={"pin": pin_or_password, "password": pin_or_password},
        )
        session.admin_token = str(data.get("accessToken") or "admin-token")
        session.is_admin = True
        session.portal = "ADMIN"
        await self.session_store.save(session)
        return session

    async def admin_get_metrics(self, session: UserSession) -> dict[str, Any]:
        data = await self._admin_request("GET", "/admin/metrics", session)
        return dict(data.get("metrics") or data)

    async def admin_get_users(self, session: UserSession) -> list[dict[str, Any]]:
        data = await self._admin_request("GET", "/admin/users", session)
        return list(data.get("users") or [])

    async def admin_get_verification_queue(self, session: UserSession) -> list[dict[str, Any]]:
        data = await self._admin_request("GET", "/admin/verification", session)
        return list(data.get("queue") or data.get("users") or [])

    async def admin_approve_verification(self, session: UserSession, user_id: str) -> dict[str, Any]:
        return await self._admin_request("POST", f"/admin/verification/{user_id}/approve", session)

    async def admin_reject_verification(self, session: UserSession, user_id: str) -> dict[str, Any]:
        return await self._admin_request("POST", f"/admin/verification/{user_id}/reject", session)

    async def admin_get_reports(self, session: UserSession) -> list[dict[str, Any]]:
        data = await self._admin_request("GET", "/admin/reports", session)
        return list(data.get("reports") or [])

    async def admin_update_report(
        self, session: UserSession, report_id: str, status: str
    ) -> dict[str, Any]:
        return await self._admin_request(
            "PATCH",
            f"/admin/reports/{report_id}",
            session,
            json_body={"status": status},
        )

    async def admin_get_payments(self, session: UserSession) -> list[dict[str, Any]]:
        data = await self._admin_request("GET", "/admin/payments", session)
        return list(data.get("payments") or [])

    async def admin_reset_conversations(self, session: UserSession) -> dict[str, Any]:
        return await self._admin_request("POST", "/payments/reset-conversations", session)

    # -------------------------------------------------------------------------
    # Talk Request & Mutual Consent System (Section 7)
    # -------------------------------------------------------------------------
    async def create_connection_request(
        self, session: UserSession, target_user_id: str
    ) -> dict[str, Any]:
        """Create a Talk / Connection request (Step 1)."""
        return await self._request(
            "POST",
            f"/connections/request/{target_user_id}",
            session=session,
        )

    async def get_incoming_connection_requests(
        self, session: UserSession
    ) -> list[dict[str, Any]]:
        """List incoming requests waiting for user's review (Step 1 recipient view)."""
        data = await self._request("GET", "/connections/incoming", session=session)
        return list(data.get("requests") or [])

    async def get_sent_connection_requests(
        self, session: UserSession
    ) -> list[dict[str, Any]]:
        """List requests sent by user."""
        data = await self._request("GET", "/connections/sent", session=session)
        return list(data.get("requests") or [])

    async def respond_connection_request(
        self, session: UserSession, request_id: str, action: str
    ) -> dict[str, Any]:
        """Accept, decline, or block a connection request (Step 3)."""
        return await self._request(
            "POST",
            f"/connections/{request_id}/respond",
            session=session,
            json_body={"action": action},
        )

    async def pay_connection_request(
        self,
        session: UserSession,
        request_id: str,
        provider: str = "TELEBIRR",
        reference: str = "",
        receipt_bank: Optional[str] = None,
        use_credit: bool = False,
    ) -> dict[str, Any]:
        """Verify payment and unlock contact exchange (Step 4 & 5).

        ``use_credit``: pay with a free connection credit instead of a receipt.
        """
        body: dict[str, Any] = {"provider": provider, "reference": reference}
        if receipt_bank:
            body["receiptBank"] = receipt_bank
        if use_credit:
            body["useCredit"] = True
        return await self._request(
            "POST",
            f"/connections/{request_id}/pay",
            session=session,
            json_body=body,
        )

    async def get_wallet(self, session: UserSession) -> dict[str, Any]:
        """Coin balance, today's game coins, top-up packages and recent transactions."""
        data = await self._request("GET", "/wallet", session=session)
        wallet = data.get("wallet") if isinstance(data.get("wallet"), dict) else {}
        try:
            session.coins = max(0, int(wallet.get("balance") or 0))
        except (TypeError, ValueError):
            pass
        return wallet

    async def topup_wallet(
        self,
        session: UserSession,
        *,
        amount_etb: int,
        reference: str,
        receipt_bank: Optional[str] = None,
    ) -> dict[str, Any]:
        """Add coins after the bot has verified a top-up receipt."""
        body: dict[str, Any] = {"amountEtb": amount_etb, "reference": reference}
        if receipt_bank:
            body["receiptBank"] = receipt_bank
        data = await self._request("POST", "/wallet/topup", session=session, json_body=body)
        wallet = data.get("wallet") if isinstance(data.get("wallet"), dict) else {}
        if "balance" in wallet:
            session.coins = max(0, int(wallet.get("balance") or 0))
        return data

    async def disconnect_connection(self, session: UserSession, request_id: str) -> dict[str, Any]:
        """End a paid connection; both people show up in each other's Explore again."""
        return await self._request("POST", f"/connections/{request_id}/disconnect", session=session)

    async def feed_photo(
        self,
        key: str,
        kind: str,
        *,
        owner_id: str = "",
        image_base64: Optional[str] = None,
    ) -> str:
        """Web address of an Explore-page photo copy ('' if it isn't stored yet).

        Without ``image_base64`` this only looks it up; with it, the copy is stored.
        """
        body: dict[str, Any] = {"key": key, "kind": kind, "ownerId": owner_id}
        if image_base64:
            body["imageBase64"] = image_base64
        try:
            data = await self._request("POST", "/feed-photos", json_body=body)
        except ApiError as exc:
            if exc.status_code == 404:
                return ""
            raise
        return str(data.get("url") or "")

    async def reconnect_connection(self, session: UserSession, request_id: str) -> dict[str, Any]:
        """Undo a disconnect (only the person who disconnected, within 10 minutes)."""
        return await self._request("POST", f"/connections/{request_id}/reconnect", session=session)

    async def get_unlocked_connections(
        self, session: UserSession
    ) -> list[dict[str, Any]]:
        """List mutual connections with unlocked contact information (Step 6)."""
        data = await self._request("GET", "/connections/unlocked", session=session)
        return list(data.get("connections") or [])

    # -------------------------------------------------------------------------
    # Photo Privacy & Permissions (Section 5 & 8)
    # -------------------------------------------------------------------------
    async def set_photo_privacy(
        self, session: UserSession, visibility: str
    ) -> dict[str, Any]:
        """Set user photo privacy to PUBLIC or PRIVATE."""
        return await self._request(
            "POST",
            "/photos/privacy",
            session=session,
            json_body={"visibility": visibility},
        )

    async def get_photo_privacy(self, session: UserSession) -> str:
        """Get user photo privacy."""
        data = await self._request("GET", "/photos/privacy", session=session)
        return str(data.get("visibility") or "PUBLIC")

    async def request_photo_permission(
        self, session: UserSession, owner_id: str
    ) -> dict[str, Any]:
        """Request permission to view private photographs (Section 8)."""
        return await self._request(
            "POST",
            f"/photos/permissions/request/{owner_id}",
            session=session,
        )

    async def get_incoming_photo_permissions(
        self, session: UserSession
    ) -> list[dict[str, Any]]:
        """List incoming requests to view private photos."""
        data = await self._request("GET", "/photos/permissions/incoming", session=session)
        return list(data.get("permissions") or [])

    async def respond_photo_permission(
        self,
        session: UserSession,
        permission_id: str,
        action: str,
        *,
        requester_id: Optional[str] = None,
        requester_tg_id: Optional[int] = None,
    ) -> dict[str, Any]:
        """Allow or decline private photo permission request."""
        body: dict[str, Any] = {"action": action}
        if requester_id:
            body["requesterId"] = requester_id
        if requester_tg_id:
            body["requesterTelegramId"] = str(requester_tg_id)
        return await self._request(
            "POST",
            f"/photos/permissions/{permission_id}/respond",
            session=session,
            json_body=body,
        )

    async def get_photo_permission_status(
        self, session: UserSession, owner_id: str
    ) -> bool:
        """Check if viewer has permission to view owner's private photos."""
        data = await self._request(
            "GET",
            f"/photos/permissions/{owner_id}/status",
            session=session,
        )
        return bool(data.get("granted", False))

    async def delete_account(self, session: UserSession) -> dict[str, Any]:
        """Permanently delete user profile and account data (Section 10 & 14)."""
        return await self._request("DELETE", "/account", session=session)

