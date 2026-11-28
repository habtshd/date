"""Unit tests for SessionStore."""

import pytest

from app.storage import SessionStore, UserSession


@pytest.mark.asyncio
async def test_session_store_crud() -> None:
    store = SessionStore(":memory:")
    await store.init()

    empty = await store.get(12345)
    assert empty.telegram_id == 12345
    assert not empty.is_authenticated

    sess = UserSession(
        telegram_id=12345,
        access_token="tok-abc",
        refresh_token="ref-xyz",
        user_id="usr-1",
        phone_number="+251911223344",
        verification_status="VERIFIED",
        has_profile=True,
    )
    await store.save(sess)

    loaded = await store.get(12345)
    assert loaded.is_authenticated
    assert loaded.is_verified
    assert loaded.user_id == "usr-1"
    assert loaded.phone_number == "+251911223344"

    all_auth = await store.list_authenticated()
    assert len(all_auth) == 1

    await store.delete(12345)
    after_delete = await store.get(12345)
    assert not after_delete.is_authenticated
    await store.close()
