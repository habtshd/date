"""Fayda IDs wait for an admin, and a failed account deletion deletes nothing."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.api_client import ApiError, BackendApiClient
from app.handlers.admin import cb_admin_decide_verification
from app.handlers.chat import delete_account_everywhere
from app.handlers.common import cb_acc_delete_confirm
from app.storage import SessionStore


async def _store():
    store = SessionStore(":memory:")
    await store.init()
    admin = await store.get(1)
    admin.is_admin = True
    await store.save(admin)
    member = await store.get(501)
    member.access_token = "tok"
    await store.save(member)
    return store


def _callback(data: str, user_id: int = 1):
    cb = MagicMock()
    cb.from_user = SimpleNamespace(id=user_id)
    cb.data = data
    cb.answer = AsyncMock()
    cb.message.answer = AsyncMock()
    cb.bot.send_message = AsyncMock()
    return cb


@pytest.mark.asyncio
async def test_new_card_is_pending_and_does_not_lock_gender():
    store = await _store()
    session = await store.get(501)
    api = BackendApiClient("http://backend.test", store)
    api._request = AsyncMock(return_value={"status": "PENDING_REVIEW", "isVerified": False, "reviewPending": True})
    result = await api.start_verification(
        session, fayda_id_number="123456789012", extracted_data={"gender": "MALE"}, card_file_id="file-1"
    )
    assert result["reviewPending"]
    assert not session.is_verified
    assert not session.fayda_gender
    assert api._request.call_args.kwargs["json_body"]["cardFileId"] == "file-1"
    await api.close()
    await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("action,status", [("approve", "VERIFIED"), ("reject", "REJECTED")])
async def test_admin_decision_reaches_the_member(action, status):
    store = await _store()
    api = MagicMock(spec=BackendApiClient)
    reply = {"telegramId": "501", "extracted": {"fullName": "Abel K", "gender": "MALE", "age": 25}}
    api.admin_approve_verification = AsyncMock(return_value=reply)
    api.admin_reject_verification = AsyncMock(return_value=reply)
    cb = _callback(f"admin:{action}:usr-tg-501")
    await cb_admin_decide_verification(cb, store, api)
    member = await store.get(501)
    assert member.verification_status == status
    assert member.is_verified == (action == "approve")
    assert cb.bot.send_message.await_args.args[0] == 501
    await store.close()


@pytest.mark.asyncio
async def test_failed_deletion_keeps_everything():
    store = await _store()
    api = MagicMock(spec=BackendApiClient)
    api.delete_account = AsyncMock(side_effect=ApiError("down", status_code=503, code="SAVE_UNAVAILABLE"))
    session = await store.get(501)
    assert not await delete_account_everywhere(None, store, api, session)
    cb = _callback("acc:delete_confirm", user_id=501)
    await cb_acc_delete_confirm(cb, store, api)
    assert cb.answer.await_args.kwargs == {"show_alert": True}
    cb.message.answer.assert_not_called()
    assert (await store.get(501)).access_token == "tok"
    await store.close()
