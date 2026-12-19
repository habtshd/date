import io

import pytest
import qrcode

from app.receipt_qr import ReceiptQrError, decode_receipt_qr_from_image, parse_receipt_qr


@pytest.mark.parametrize(
    ("text", "bank", "reference"),
    [
        ("https://apps.cbe.com.et:100/?id=FT25123ABCDE12345678", "Commercial Bank of Ethiopia (CBE)", "FT25123ABCDE"),
        ("https://transactioninfo.ethiotelecom.et/receipt/CHK1ABCD2E", "Telebirr", "CHK1ABCD2E"),
        ("https://cs.bankofabyssinia.com/slip/?trx=FT24310XYZ1234", "Bank of Abyssinia", "FT24310XYZ1234"),
        ("https://awashpay.awashbank.com:8225/-2H1TXN98765A", "Awash Bank", "2H1TXN98765A"),
        ("https://receipt.dashensuperapp.com/receipt/DSH998877", "Dashen Bank", "DSH998877"),
        ("Transaction ID: AB12CD34EF", "Bank transfer", "AB12CD34EF"),
        ("Paid 150 ETB ref FT25001ABC123 thanks", "Bank transfer", "FT25001ABC123"),
    ],
)
def test_parse_receipt_qr_all_banks(text, bank, reference):
    data = parse_receipt_qr(text)
    assert data.bank == bank
    assert data.reference == reference


@pytest.mark.parametrize("text", ["", "hello world", "https://example.com/"])
def test_parse_receipt_qr_rejects_non_receipts(text):
    with pytest.raises(ReceiptQrError):
        parse_receipt_qr(text)


def test_decode_receipt_qr_from_image():
    img = qrcode.make("https://cs.bankofabyssinia.com/slip/?trx=FT24310XYZ1234")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = decode_receipt_qr_from_image(buf.getvalue())
    assert data.bank == "Bank of Abyssinia"
    assert data.reference == "FT24310XYZ1234"


def test_decode_receipt_qr_no_qr():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (200, 200), "white").save(buf, format="PNG")
    with pytest.raises(ReceiptQrError):
        decode_receipt_qr_from_image(buf.getvalue())
