"""Unit tests for BackendApiClient with httpx.MockTransport."""

import json

import httpx
import pytest

from app.api_client import ApiError, BackendApiClient
from app.storage import SessionStore, UserSession


@pytest.mark.asyncio
async def test_api_client_auth_discovery_payment_and_chat() -> None:
    store = SessionStore(":memory:")
    await store.init()

    unlocked = {"value": False}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/v1/auth/send-otp":
            return httpx.Response(200, json={"success": True, "demoCode": "123456"})
        if path == "/api/v1/auth/verify-otp":
            return httpx.Response(
                200,
                json={
                    "accessToken": "acc-1",
                    "refreshToken": "ref-1",
                    "user": {
                        "id": "usr-1",
                        "phoneNumber": "+251911223344",
                        "verificationStatus": "VERIFIED",
                        "hasProfile": True,
                    },
                },
            )
        if path == "/api/v1/discovery":
            assert request.headers.get("Authorization") == "Bearer acc-1"
            return httpx.Response(
                200,
                json={
                    "profiles": [
                        {"userId": "usr-2", "firstName": "Bethlehem", "age": 24, "city": "Addis Ababa"}
                    ]
                },
            )
        if path == "/api/v1/likes/usr-2":
            return httpx.Response(200, json={"matched": True, "conversationId": "conv-1"})
        if path == "/api/v1/conversations/conv-1/messages" and request.method == "POST":
            if not unlocked["value"]:
                return httpx.Response(
                    402,
                    json={"error": "PAYMENT_REQUIRED", "message": "Pay 150 ETB to unlock"},
                )
            body = json.loads(request.content.decode())
            return httpx.Response(
                200,
                json={"success": True, "message": {"id": "m-1", "content": body["content"]}},
            )
        if path == "/api/v1/payments/create":
            unlocked["value"] = True
            return httpx.Response(
                200,
                json={"success": True, "status": "SUCCESS", "transactionRef": "CHP-12345"},
            )
        return httpx.Response(404, json={"error": "NOT_FOUND"})

    api = BackendApiClient(
        base_url="http://test.local/api/v1",
        session_store=store,
        transport=httpx.MockTransport(handler),
    )

    otp_res = await api.send_otp("+251911223344")
    assert otp_res["demoCode"] == "123456"

    sess = await api.verify_otp(UserSession(telegram_id=99), "+251911223344", "123456")
    assert sess.access_token == "acc-1"
    assert sess.is_verified

    feed = await api.get_discovery(sess)
    assert len(feed) == 1
    assert feed[0]["firstName"] == "Bethlehem"

    like_res = await api.like_user(sess, "usr-2")
    assert like_res["matched"] is True

    with pytest.raises(ApiError) as exc_info:
        await api.send_message(sess, "conv-1", "Selam!")
    assert exc_info.value.is_payment_required

    pay_res = await api.create_payment(sess, "conv-1", "CHAPA")
    assert pay_res["status"] == "SUCCESS"

    msg_res = await api.send_message(sess, "conv-1", "Selam!")
    assert msg_res["content"] == "Selam!"

    await api.close()
    await store.close()


@pytest.mark.asyncio
async def test_api_client_auto_refreshes_on_401() -> None:
    store = SessionStore(":memory:")
    await store.init()
    sess = UserSession(telegram_id=77, access_token="expired", refresh_token="ref-ok")
    await store.save(sess)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/refresh":
            return httpx.Response(200, json={"accessToken": "fresh-token", "refreshToken": "ref-2"})
        if request.url.path == "/api/v1/posts":
            if request.headers.get("Authorization") == "Bearer expired":
                return httpx.Response(401, json={"error": "UNAUTHORIZED", "message": "Expired"})
            return httpx.Response(200, json={"posts": [{"id": "p-1", "content": "Buna?"}]})
        return httpx.Response(404)

    api = BackendApiClient(
        base_url="http://test.local/api/v1",
        session_store=store,
        transport=httpx.MockTransport(handler),
    )

    posts = await api.get_posts(sess)
    assert len(posts) == 1
    stored = await store.get(77)
    assert stored.access_token == "fresh-token"

    await api.close()
    await store.close()
