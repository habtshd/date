"""Read the QR code on a payment receipt screenshot (Telebirr, CBE).

The QR on a Telebirr receipt points to the official receipt page
(transactioninfo.ethiotelecom.et/receipt/<transaction id>). We only take the
transaction ID from it; the amount is checked by the backend against the
official receipt, never trusted from the image.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qs, urlparse

import zxingcpp
from PIL import Image

from .fayda_qr import _candidate_images

TELEBIRR_HOSTS = ("transactioninfo.ethiotelecom.et", "ethiotelecom.et", "telebirr")
CBE_HOSTS = ("apps.cbe.com.et", "cbe.com.et")

# Telebirr transaction numbers look like "CHL3K8F2TQ": letters and digits, 8-12 chars.
_TELEBIRR_ID_RE = re.compile(r"^[A-Z][A-Z0-9]{7,11}$")
_CBE_ID_RE = re.compile(r"^FT[A-Z0-9]{8,}$")


@dataclass
class ReceiptQr:
    provider: str  # TELEBIRR | CBE | UNKNOWN
    transaction_id: str
    raw: str


def decode_qr_texts(image_bytes: bytes) -> list[str]:
    """Return the text of every QR code found in the image (empty list if none)."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception:
        return []
    found: list[str] = []
    for binarizer in (zxingcpp.Binarizer.LocalAverage, zxingcpp.Binarizer.GlobalHistogram):
        for candidate in _candidate_images(img):
            for res in zxingcpp.read_barcodes(
                candidate,
                formats=zxingcpp.BarcodeFormat.QRCode,
                try_rotate=True,
                try_invert=True,
                try_downscale=True,
                binarizer=binarizer,
            ):
                text = (res.text or "").strip()
                if text and text not in found:
                    found.append(text)
            if found:
                return found
    return found


def parse_receipt_qr(text: str) -> Optional[ReceiptQr]:
    raw = (text or "").strip()
    if not raw:
        return None

    if "://" in raw or raw.lower().startswith(("www.", "transactioninfo.", "apps.cbe")):
        url = urlparse(raw if "://" in raw else f"https://{raw}")
        host = (url.hostname or "").lower()
        query = parse_qs(url.query)
        path_parts = [p for p in url.path.split("/") if p]

        if any(h in host for h in TELEBIRR_HOSTS):
            tx = ""
            if "receipt" in path_parts and path_parts.index("receipt") + 1 < len(path_parts):
                tx = path_parts[path_parts.index("receipt") + 1]
            for key in ("id", "tid", "transactionId", "trx", "receipt"):
                if not tx and query.get(key):
                    tx = query[key][0]
            if not tx and path_parts:
                tx = path_parts[-1]
            tx = tx.strip().upper()
            return ReceiptQr("TELEBIRR", tx, raw) if tx else None

        if any(h in host for h in CBE_HOSTS):
            tx = (query.get("id") or [""])[0].strip().upper()
            return ReceiptQr("CBE", tx, raw) if tx else None

        return ReceiptQr("UNKNOWN", "", raw)

    upper = raw.upper()
    if _CBE_ID_RE.match(upper):
        return ReceiptQr("CBE", upper, raw)
    if _TELEBIRR_ID_RE.match(upper):
        return ReceiptQr("TELEBIRR", upper, raw)
    return ReceiptQr("UNKNOWN", "", raw)


def read_receipt_qr(image_bytes: bytes) -> tuple[Optional[ReceiptQr], list[str]]:
    """Decode the image and return (best receipt match, all QR texts found)."""
    texts = decode_qr_texts(image_bytes)
    parsed = [p for p in (parse_receipt_qr(t) for t in texts) if p]
    for wanted in ("TELEBIRR", "CBE"):
        for p in parsed:
            if p.provider == wanted and p.transaction_id:
                return p, texts
    return (parsed[0] if parsed else None), texts
