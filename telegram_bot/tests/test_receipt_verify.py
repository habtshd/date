from dataclasses import replace
from datetime import datetime, timezone

import httpx
import pytest

from app.receipt_qr import ReceiptQrData
from app.receipt_verify import (
    ReceiptDetails,
    ReceiptNotFound,
    account_matches,
    check_details,
    parse_boa_json,
    parse_cbe_text,
    parse_telebirr_html,
    receipt_too_old,
    verify_receipt,
)

_NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("shown", "expected", "ok"),
    [
        ("0901779055", "0901779055", True),
        ("251901779055", "0901779055", True),
        ("2519****9055", "0901779055", True),
        ("09****9055", "0901779055", True),
        ("2519****1234", "0901779055", False),
        ("1000307547717", "1000307547717", True),
        ("1********7717", "1000307547717", True),
        ("1****7717", "1000307547717", False),  # wrong length unless it's the old CBE PDF format
        ("1****7718", "1000307547717", False),
        ("257237327", "257237327", True),
        ("25****327", "257237327", True),
        ("****7", "257237327", False),  # too few digits shown
        ("", "257237327", False),
    ],
)
def test_account_matches(shown, expected, ok):
    assert account_matches(shown, expected) is ok


def _details(account="1****7717", amount=150.0, status=""):
    digits = account.replace("*", "")
    source = "Telebirr" if digits.startswith("2519") or digits.startswith("09") else (
        "Bank of Abyssinia" if digits.startswith("257") else "Commercial Bank of Ethiopia")
    return ReceiptDetails(source=source, reference="FT1", receiver_account=account, amount=amount,
                          status=status, fixed_mask=source == "Commercial Bank of Ethiopia")


def test_check_details_verified():
    result = check_details(_details())
    assert result.verified
    assert result.account["id"] == "cbe"


@pytest.mark.parametrize("amount", [149.0, 151.0, 300.0, 15.0])
def test_check_details_wrong_amount(amount):
    result = check_details(_details(amount=amount))
    assert not result.verified
    assert "exactly 150 ETB" in result.reason


def test_check_details_wrong_account():
    result = check_details(_details(account="1****9999"))
    assert not result.verified
    assert "official accounts" in result.reason


def test_check_details_not_completed():
    assert not check_details(_details(account="2519****9055", status="Failed")).verified
    assert check_details(_details(account="2519****9055", status="Completed")).verified


TELEBIRR_HTML = """
<table>
<tr><td>የከፋይ ስም/Payer Name</td><td>Abebe Kebede</td></tr>
<tr><td>የገንዘብ ተቀባይ ስም/Credited Party name</td><td>Habtamu</td></tr>
<tr><td>የገንዘብ ተቀባይ ቴሌብር ቁ./Credited party account no</td><td>2519****9055</td></tr>
<tr><td>የክፍያው ሁኔታ/transaction status</td><td>Completed</td></tr>
</table>
<table>
<tr><td>የክፍያ ቁጥር/Invoice No.</td><td>የክፍያ ቀን/Payment date</td><td>የተከፈለው መጠን/Settled Amount</td></tr>
<tr><td>CHK1ABCD2E</td><td>19-12-2026 10:00:00</td><td>150.00 Birr</td></tr>
</table>
"""


def test_parse_telebirr_html():
    d = parse_telebirr_html(TELEBIRR_HTML, "CHK1ABCD2E")
    assert d.receiver_account == "2519****9055"
    assert d.amount == 150.0
    assert d.status == "Completed"
    assert d.paid_on == "19-12-2026 10:00:00"
    assert check_details(d, now=_NOW).verified


def test_parse_telebirr_not_found():
    with pytest.raises(ReceiptNotFound):
        parse_telebirr_html("<div>This request is not correct</div>", "X")


def test_parse_boa_json():
    data = {"body": [{"Payer's Name": "Abebe", "Receiver's Account": "257237327", "Transferred Amount": "150.00 ETB"}]}
    d = parse_boa_json(data, "FT1")
    assert check_details(d).verified


def test_parse_boa_invalid():
    with pytest.raises(ReceiptNotFound):
        parse_boa_json({"body": [{"Payer's Name": "Invalid reference number"}]}, "FT1")


def test_parse_cbe_text_uses_receiver_account_not_payer():
    text = "Payer\nAbebe Kebede\nAccount\n1****1234\nReceiver\nHabtamu\nAccount\n1****7717\nTransferred Amount\n150.00 ETB\n"
    d = parse_cbe_text(text, "FT1")
    assert d.receiver_account == "1****7717"
    assert d.amount == 150.0
    assert check_details(d).verified


def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_verify_receipt_telebirr_qr():
    def handler(request):
        assert request.url.host == "transactioninfo.ethiotelecom.et"
        return httpx.Response(200, text=TELEBIRR_HTML)

    async with _client(handler) as client:
        receipt = ReceiptQrData(bank="Telebirr", reference="CHK1ABCD2E", url=None, raw="")
        result = await verify_receipt(receipt, client=client)
    assert result.verified


@pytest.mark.asyncio
async def test_verify_receipt_boa_wrong_amount():
    def handler(request):
        return httpx.Response(200, json={"body": [{"Receiver's Account": "257237327", "Transferred Amount": "200.00 ETB"}]})

    async with _client(handler) as client:
        receipt = ReceiptQrData(bank="Bank of Abyssinia", reference="FT1", url=None, raw="")
        result = await verify_receipt(receipt, client=client)
    assert not result.verified and "200.00 ETB" in result.reason


@pytest.mark.asyncio
async def test_verify_receipt_other_bank_not_checked():
    async with _client(lambda r: httpx.Response(500)) as client:
        receipt = ReceiptQrData(bank="Awash Bank", reference="X1234567", url=None, raw="")
        result = await verify_receipt(receipt, client=client)
    assert not result.verified


@pytest.mark.asyncio
async def test_verify_receipt_bank_unreachable_is_not_verified():
    def handler(request):
        raise httpx.ConnectError("down")

    async with _client(handler) as client:
        result = await verify_receipt(typed_reference="CHK1ABCD2E", client=client)
    assert not result.verified and "couldn't reach" in result.reason


CBE_MB_JSON = {
    "id": "FT2635389Y0T",
    "debitAccountNo": "1********5683",
    "creditAccountNo": "1********7717",
    "creditAccountHolder": "Test Receiver",
    "debitAccountHolder": "Someone Else",  # third-party payer is fine
    "amountCredited": "150.00",
    "amountDebited": "150.00",
    "isOtherBank": False,
    "status": "COMPLETED",
}


@pytest.mark.asyncio
async def test_verify_cbe_mobile_receipt_link():
    def handler(request):
        assert request.url.host == "mb.cbe.com.et"
        assert request.url.path.endswith("/transaction-detail/v2-abcDEF123")
        assert request.headers["X-App-ID"]
        return httpx.Response(200, json=CBE_MB_JSON)

    async with _client(handler) as client:
        receipt = ReceiptQrData(
            bank="Commercial Bank of Ethiopia (CBE)",
            reference="v2-abcDEF123",
            url="https://mbreciept.cbe.com.et/v2-abcDEF123",
            raw="",
        )
        result = await verify_receipt(receipt, client=client)
    assert result.verified
    assert result.details.reference == "FT2635389Y0T"  # dedupe on the real transaction id
    assert result.account["id"] == "cbe"


@pytest.mark.asyncio
async def test_cbe_mobile_receipt_wrong_amount_and_other_bank():
    from app.receipt_verify import parse_cbe_mb_json

    assert not check_details(parse_cbe_mb_json({**CBE_MB_JSON, "amountCredited": "149.00"}, "t")).verified
    to_boa = {**CBE_MB_JSON, "creditAccountNo": "1********0001", "isOtherBank": True, "externalAccountNumber": "257237327"}
    result = check_details(parse_cbe_mb_json(to_boa, "t"))
    assert result.verified and result.account["id"] == "boa"
    elsewhere = {**CBE_MB_JSON, "creditAccountNo": "1********1111"}
    assert not check_details(parse_cbe_mb_json(elsewhere, "t")).verified


def test_fayda_signature_is_not_claimed_as_verified():
    from app.fayda_qr import validate_fayda_authenticity

    res = validate_fayda_authenticity("x", {"SIGN": "abc"}, "1234567812345678", 25)
    assert not any("Verified" in n for n in res.notes)
    assert any("not checked" in n for n in res.notes)



@pytest.mark.parametrize(
    "shown,source,ok",
    [
        ("2519****9055", "Telebirr", True),
        ("2519*****9055", "Telebirr", False),   # one digit too many
        ("****7717", "Telebirr", False),        # a Telebirr number ending 7717 is not our CBE account
        ("1********7717", "Commercial Bank of Ethiopia", True),
        ("1*******7717", "Commercial Bank of Ethiopia", False),  # wrong length (CBE mobile)
        ("257237327", "Telebirr", False),       # BOA account number on a Telebirr receipt
    ],
)
def test_receipt_must_be_same_bank_and_right_length(shown, source, ok):
    d = ReceiptDetails(source=source, reference="FT1", receiver_account=shown, amount=150.0)
    assert check_details(d).verified is ok


def test_old_cbe_pdf_mask_still_matches():
    assert account_matches("1****7717", "1000307547717", exact_length=False)


def test_cbe_transfer_to_other_bank_can_pay_our_telebirr_not_our_cbe():
    from app.receipt_verify import parse_cbe_mb_json

    base = {**CBE_MB_JSON, "isOtherBank": True, "externalAccountNumber": "2519****9055"}
    assert check_details(parse_cbe_mb_json(base, "t")).verified
    other = {**CBE_MB_JSON, "isOtherBank": True, "externalAccountNumber": "1********7717"}
    assert not check_details(parse_cbe_mb_json(other, "t")).verified


@pytest.mark.parametrize(
    ("paid_on", "too_old"),
    [
        ("19-12-2026 10:00:00", False),     # Telebirr, today
        ("12/18/2026, 2:20:45 PM", False),  # CBE PDF, yesterday
        ("2026-12-17T09:00:00Z", False),    # ISO, two days ago
        ("10-12-2026 10:00:00", True),      # nine days ago
        ("01/01/2026", True),
        ("", False),                        # no date on the receipt: don't block
        ("not a date", False),
        ("12/05/2026 10:00", False),        # 12 May or 5 Dec? Dec 5 is too old, but read both
    ],
)
def test_receipt_age(paid_on, too_old):
    if paid_on == "12/05/2026 10:00":
        # both readings (12 May, 5 Dec) are old on 19 Dec
        assert receipt_too_old(paid_on, _NOW) is True
        assert receipt_too_old(paid_on, datetime(2026, 12, 6, tzinfo=timezone.utc)) is False
        return
    assert receipt_too_old(paid_on, _NOW) is too_old


def test_old_receipt_is_not_verified():
    d = replace(_details(), paid_on="01-11-2026 09:00:00")
    result = check_details(d, now=_NOW)
    assert not result.verified
    assert "last 3 days" in result.reason


def test_cbe_pdf_payment_date_is_read():
    text = "Receiver\nAgar Dating\nAccount\n1****7717\nPayment Date & Time\n12/19/2026, 9:15:02 AM\nTransferred Amount\n150.00 ETB"
    d = parse_cbe_text(text, "FT1")
    assert d.paid_on == "12/19/2026, 9:15:02 AM"
    assert check_details(d, now=_NOW).verified
