"""Read the QR code on a payment receipt from any Ethiopian bank or wallet.

Receipts from CBE, Bank of Abyssinia, Telebirr, Awash, Dashen and other banks carry a
QR code that usually holds a receipt link (for example
``https://apps.cbe.com.et:100/?id=FT25123ABCDE12345678`` or
``https://transactioninfo.ethiotelecom.et/receipt/CHK1ABCD2E``) or just the
transaction reference. This module finds that QR, works out which bank issued it and
pulls out the transaction reference so it can be sent with the payment.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qs, urlparse

from PIL import Image
import zxingcpp

from .fayda_qr import _candidate_images


class ReceiptQrError(ValueError):
    """Raised when a receipt image has no readable payment QR code."""


@dataclass(frozen=True)
class ReceiptQrData:
    bank: str
    reference: str
    url: Optional[str]
    raw: str


# Host keyword -> bank name. Checked in order, so more specific keywords come first.
_BANK_HOSTS: tuple[tuple[str, str], ...] = (
    ("cbebirr", "CBE Birr"),
    ("cbe.com.et", "Commercial Bank of Ethiopia (CBE)"),
    ("ethiotelecom", "Telebirr"),
    ("telebirr", "Telebirr"),
    ("bankofabyssinia", "Bank of Abyssinia"),
    ("awash", "Awash Bank"),
    ("dashen", "Dashen Bank"),
    ("wegagen", "Wegagen Bank"),
    ("hibret", "Hibret Bank"),
    ("nibbank", "Nib International Bank"),
    ("zemen", "Zemen Bank"),
    ("coopbank", "Cooperative Bank of Oromia"),
    ("abaybank", "Abay Bank"),
    ("bunna", "Bunna Bank"),
    ("amharabank", "Amhara Bank"),
    ("berhan", "Berhan Bank"),
    ("enat", "Enat Bank"),
    ("lionbank", "Lion International Bank"),
    ("oromiabank", "Oromia Bank"),
    ("globalbank", "Global Bank Ethiopia"),
    ("siinqee", "Siinqee Bank"),
    ("ahadu", "Ahadu Bank"),
    ("tsedey", "Tsedey Bank"),
    ("gadaa", "Gadaa Bank"),
    ("zamzam", "ZamZam Bank"),
    ("hijra", "Hijra Bank"),
    ("safaricom", "M-Pesa (Safaricom)"),
    ("mpesa", "M-Pesa (Safaricom)"),
    ("kacha", "Kacha"),
    ("chapa", "Chapa"),
)

_REF_PARAMS = (
    "id", "trx", "ref", "reference", "txn", "txnid", "transactionid",
    "transaction_id", "tid", "tx_ref", "receipt", "receiptno", "receipt_no",
)

_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{5,39}$")
# Core-banking (T24) references used by CBE, Abyssinia, Awash and others: "FT" + ~10 chars.
_FT_RE = re.compile(r"\bFT[A-Z0-9]{8,14}\b")
# CBE packs the FT reference and the last 8 digits of the account into one id.
_CBE_ID_RE = re.compile(r"^(FT[A-Z0-9]{10})\d{8}$")
_LABELLED_REF_RE = re.compile(
    r"(?:transaction|txn|trx|reference|ref|receipt)\s*(?:id|no|number|#)?\s*[:=#]\s*([A-Za-z0-9_-]{6,40})",
    re.IGNORECASE,
)


def _bank_from_host(host: str) -> Optional[str]:
    host = host.lower()
    for keyword, bank in _BANK_HOSTS:
        if keyword in host:
            return bank
    return None


def _clean_ref(value: str) -> Optional[str]:
    value = value.strip().strip("-/").strip()
    if not _REF_RE.match(value):
        return None
    cbe = _CBE_ID_RE.match(value.upper())
    if cbe:
        return cbe.group(1)
    return value


def _ref_from_url(url: str) -> Optional[str]:
    parsed = urlparse(url)
    query = {k.lower(): v for k, v in parse_qs(parsed.query).items()}
    for key in _REF_PARAMS:
        for value in query.get(key, []):
            ref = _clean_ref(value)
            if ref:
                return ref
    segments = [s for s in parsed.path.split("/") if s]
    for segment in reversed(segments):
        ref = _clean_ref(segment)
        if ref and not ref.lower().endswith((".html", ".php", ".aspx")):
            return ref
    if parsed.fragment:
        return _clean_ref(parsed.fragment)
    return None


def parse_receipt_qr(text: str) -> ReceiptQrData:
    """Turn the text inside a receipt QR into a bank name and transaction reference."""
    raw = (text or "").strip()
    if not raw:
        raise ReceiptQrError("The QR code on this receipt is empty.")

    url_match = re.search(r"https?://\S+", raw, re.IGNORECASE)
    if url_match:
        url = url_match.group(0).rstrip(").,;'\"")
        bank = _bank_from_host(urlparse(url).netloc) or "Bank transfer"
        ref = _ref_from_url(url)
        if ref:
            return ReceiptQrData(bank=bank, reference=ref, url=url, raw=raw)

    ft = _FT_RE.search(raw.upper())
    if ft:
        return ReceiptQrData(bank="Bank transfer", reference=ft.group(0), url=None, raw=raw)

    labelled = _LABELLED_REF_RE.search(raw)
    if labelled:
        ref = _clean_ref(labelled.group(1))
        if ref:
            return ReceiptQrData(bank="Bank transfer", reference=ref, url=None, raw=raw)

    single = _clean_ref(raw)
    if single and any(ch.isdigit() for ch in single):
        return ReceiptQrData(bank="Bank transfer", reference=single, url=None, raw=raw)

    raise ReceiptQrError(
        "This QR code doesn't look like a payment receipt. "
        "Please send the receipt screenshot from your bank or Telebirr app."
    )


def clean_typed_reference(text: str) -> Optional[str]:
    """Return a transaction reference the user typed, or None if it doesn't look like one."""
    value = (text or "").strip()
    if not _REF_RE.match(value) or not any(ch.isdigit() for ch in value):
        return None
    return value


def decode_receipt_qr_from_image(image_bytes: bytes) -> ReceiptQrData:
    """Find the QR on a receipt screenshot and read the bank and transaction reference."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception as exc:
        raise ReceiptQrError("Could not read this image. Please send a JPG or PNG screenshot.") from exc

    last_error: Optional[ReceiptQrError] = None
    for binarizer in (zxingcpp.Binarizer.LocalAverage, zxingcpp.Binarizer.GlobalHistogram):
        for candidate in _candidate_images(img):
            results = zxingcpp.read_barcodes(
                candidate,
                formats=zxingcpp.BarcodeFormat.QRCode,
                try_rotate=True,
                try_invert=True,
                try_downscale=True,
                binarizer=binarizer,
            )
            for res in results:
                text = res.text or bytes(res.bytes or b"").decode("utf-8", "ignore")
                if not text:
                    continue
                try:
                    return parse_receipt_qr(text)
                except ReceiptQrError as exc:
                    last_error = exc

    if last_error:
        raise last_error
    raise ReceiptQrError(
        "No QR code found on this receipt. Send a clear screenshot of the full receipt, "
        "or type the transaction reference instead."
    )
