"""A Fayda ID already used by another account must not verify this one."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.api_client import ApiError
from app.storage import SessionStore


@pytest.mark.asyncio
async def test_already_used_fayda_id_is_refused_with_support_message():
    from app.handlers.verification import _complete_fayda_qr_verification

    store = SessionStore(":memory:")
    await store.init()
    sess = await store.get(501)
    api = MagicMock()
    api.start_verification = AsyncMock(
        side_effect=ApiError("used", 409, "FAYDA_ALREADY_USED")
    )
    msg = MagicMock()
    msg.answer = AsyncMock()
    state = MagicMock()
    state.clear = AsyncMock()
    qr = SimpleNamespace(fayda_id="1234567812345678", extracted_fields={}, gender="MALE")
    await _complete_fayda_qr_verification(msg, state, store, api, sess, qr)

    text = msg.answer.call_args[0][0]
    assert "Already Used" in text and "@habtemariamD" in text
    assert (await store.get(501)).verification_status != "VERIFIED"
    await store.close()
