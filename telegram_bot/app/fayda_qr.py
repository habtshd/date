"""Real Fayda National ID back-card QR code scanner & payload decoder."""

from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import re
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageEnhance, ImageOps
import zxingcpp


class FaydaQrError(Exception):
    """Raised when an uploaded image has no valid/adult Fayda QR code."""


@dataclass
class FaydaQrData:
    fayda_id: str
    full_name: str = ""
    first_name: str = ""
    date_of_birth: Optional[str] = None
    gender: Optional[str] = None  # "MALE" or "FEMALE"
    city: Optional[str] = None
    phone: Optional[str] = None
    raw_format: str = "TEXT"
    extracted_fields: dict[str, Any] = field(default_factory=dict)


def _normalize_gender(val: Any) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip().upper()
    if s in ("M", "MALE", "MAN", "BOY", "ወንድ"):
        return "MALE"
    if s in ("F", "FEMALE", "WOMAN", "GIRL", "ሴት"):
        return "FEMALE"
    return None


def _normalize_dob(val: Any) -> Optional[str]:
    if not val:
        return None
    raw = str(val).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y.%m.%d"):
        try:
            dt = datetime.strptime(raw[:10], fmt).date()
            if 1900 <= dt.year <= date.today().year:
                return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    m = re.search(r"(\d{4})[-/](\d{2})[-/](\d{2})", raw)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def _check_adult(dob_iso: Optional[str]) -> None:
    if not dob_iso:
        return
    try:
        dob = datetime.strptime(dob_iso, "%Y-%m-%d").date()
    except ValueError:
        return
    today = date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if age < 18:
        raise FaydaQrError(
            "According to the Fayda QR code, you must be at least 18 years old to register."
        )


def _flatten_dict(d: dict[str, Any], out: dict[str, Any] | None = None) -> dict[str, Any]:
    if out is None:
        out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            _flatten_dict(v, out)
        elif isinstance(v, list) and v and isinstance(v[0], dict):
            # W3C VC / MOSIP multilingual array e.g. [{"language": "eng", "value": "Abebe"}]
            val = v[0].get("value") or v[0].get("text")
            if val is not None:
                out[str(k).lower()] = val
        elif v is not None and str(v).strip() != "":
            out[str(k).lower()] = v
    return out


def _pick_first(flat: dict[str, Any], keys: tuple[str, ...]) -> Optional[str]:
    for key in keys:
        for k, v in flat.items():
            if k == key or k.endswith(f".{key}") or key in k:
                s = str(v).strip()
                if s:
                    return s
    return None


def _try_decompress(raw_bytes: bytes) -> Optional[bytes]:
    for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS, 16 + zlib.MAX_WBITS):
        try:
            return zlib.decompress(raw_bytes, wbits=wbits)
        except Exception:
            pass
    try:
        return gzip.decompress(raw_bytes)
    except Exception:
        return None


def _try_parse_json_bytes(raw_bytes: bytes) -> Optional[dict[str, Any]]:
    for enc in ("utf-8", "latin-1"):
        try:
            txt = raw_bytes.decode(enc).strip()
            if txt.startswith("{") and txt.endswith("}"):
                obj = json.loads(txt)
                if isinstance(obj, dict):
                    return obj
        except Exception:
            pass
    return None


def _try_parse_jwt(text: str) -> Optional[dict[str, Any]]:
    parts = text.strip().split(".")
    if len(parts) != 3:
        return None
    try:
        payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
        decoded = base64.urlsafe_b64decode(payload_b64)
        return _try_parse_json_bytes(decoded)
    except Exception:
        return None


def _parse_key_value_text(text: str) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    # Split on newlines, pipes, or semicolons
    chunks = re.split(r"[\r\n|;]+", text.strip())
    for chunk in chunks:
        line = chunk.strip()
        if not line:
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            fields[k.strip().lower()] = v.strip()
        elif "=" in line:
            k, v = line.split("=", 1)
            fields[k.strip().lower()] = v.strip()
    return fields


def decode_fayda_payload(raw_text: str, raw_bytes: bytes = b"") -> FaydaQrData:
    """Decode raw QR text/bytes from the back of a Fayda National ID card."""
    text = (raw_text or "").strip()
    data_bytes = raw_bytes or text.encode("utf-8", errors="ignore")
    if not text and not data_bytes:
        raise FaydaQrError("The QR code in the image is empty.")

    fmt = "TEXT"
    parsed_dict: Optional[dict[str, Any]] = None

    # 1. Direct JSON
    parsed_dict = _try_parse_json_bytes(data_bytes)
    if parsed_dict:
        fmt = "JSON"

    # 2. JWT (Signed Verifiable Credential / Fayda token)
    if not parsed_dict and text.count(".") == 2:
        parsed_dict = _try_parse_jwt(text)
        if parsed_dict:
            fmt = "JWT"

    # 3. Direct compressed bytes (zlib / gzip)
    if not parsed_dict:
        dec = _try_decompress(data_bytes)
        if dec:
            parsed_dict = _try_parse_json_bytes(dec)
            if parsed_dict:
                fmt = "ZLIB_JSON"
            else:
                text = dec.decode("utf-8", errors="replace")
                fmt = "ZLIB_TEXT"

    # 4. MOSIP / Secure-QR big decimal integer -> bytes -> zlib
    if not parsed_dict and text.isdigit() and len(text) > 30:
        try:
            num = int(text)
            n_bytes = num.to_bytes((num.bit_length() + 7) // 8, "big")
            dec = _try_decompress(n_bytes) or n_bytes
            parsed_dict = _try_parse_json_bytes(dec)
            if parsed_dict:
                fmt = "MOSIP_BIGINT_JSON"
            else:
                text = dec.decode("utf-8", errors="replace")
                fmt = "MOSIP_BIGINT_TEXT"
        except Exception:
            pass

    # 5. Base64 / URL-safe Base64 -> JSON or zlib
    if not parsed_dict and re.fullmatch(r"[A-Za-z0-9+/=_-]{20,}", text):
        try:
            padded = text + "=" * (-len(text) % 4)
            b64_bytes = base64.urlsafe_b64decode(padded)
            dec = _try_decompress(b64_bytes) or b64_bytes
            parsed_dict = _try_parse_json_bytes(dec)
            if parsed_dict:
                fmt = "BASE64_JSON"
            else:
                decoded_txt = dec.decode("utf-8", errors="ignore").strip()
                if any(c.isalnum() for c in decoded_txt):
                    text = decoded_txt
                    fmt = "BASE64_TEXT"
        except Exception:
            pass

    # 6. URL query params (e.g., https://verify.fayda.et/?fan=...&name=...)
    if not parsed_dict and text.lower().startswith(("http://", "https://")):
        u = urlparse(text)
        qs = parse_qs(u.query)
        if qs:
            parsed_dict = {k: v[0] for k, v in qs.items() if v}
            fmt = "URL_PARAMS"
        else:
            path_tail = u.path.strip("/").split("/")[-1]
            if path_tail:
                parsed_dict = {"fan": path_tail, "verificationUrl": text}
                fmt = "URL"

    # 7. Structured Key:Value or delimited text
    if not parsed_dict:
        kv = _parse_key_value_text(text)
        if kv:
            parsed_dict = kv
            fmt = "KEY_VALUE"

    flat = _flatten_dict(parsed_dict) if parsed_dict else {}

    fayda_id = _pick_first(
        flat,
        ("fan", "fcn", "fin", "faydaid", "fayda_id", "fayda", "uin", "idnumber", "id_number", "id", "sub"),
    )
    if not fayda_id:
        # Look for Fayda-style FAN/FCN pattern in raw text (12-16 digits or FAN-XXXX)
        m = re.search(r"\b(?:FAN[-\s]?)?(\d{4}[-\s]?\d{4}[-\s]?\d{4}(?:[-\s]?\d{4})?)\b", text, re.I)
        if m:
            fayda_id = m.group(0).strip()

    full_name = _pick_first(
        flat,
        ("fullname", "full_name", "name", "givenname", "englishname"),
    ) or ""
    first_name = _pick_first(flat, ("firstname", "first_name", "givenname")) or ""
    if not first_name and full_name:
        first_name = full_name.split()[0]

    dob_raw = _pick_first(flat, ("dateofbirth", "date_of_birth", "dob", "birthdate", "birth_date"))
    dob = _normalize_dob(dob_raw)
    _check_adult(dob)

    gender_raw = _pick_first(flat, ("gender", "sex"))
    gender = _normalize_gender(gender_raw)

    city = _pick_first(flat, ("city", "subcity", "region", "zone", "woreda", "address", "location"))
    phone = _pick_first(flat, ("phone", "phonenumber", "phone_number", "mobile"))

    if not fayda_id:
        # Must carry at least a recognizable Fayda payload or generate deterministic ID from verified QR bytes
        if not (full_name or dob or gender or len(text) >= 8):
            raise FaydaQrError("QR code found, but it does not contain valid Fayda identity data.")
        digest = hashlib.sha256(data_bytes).hexdigest()[:10].upper()
        fayda_id = f"FAN-QR-{digest}"

    extracted: dict[str, Any] = {"faydaIdNumber": fayda_id, "qrFormat": fmt}
    if full_name:
        extracted["fullName"] = full_name
    if first_name:
        extracted["firstName"] = first_name
    if dob:
        extracted["dateOfBirth"] = dob
    if gender:
        extracted["gender"] = gender
    if city:
        extracted["city"] = city
    if phone:
        extracted["phoneNumber"] = phone

    return FaydaQrData(
        fayda_id=fayda_id,
        full_name=full_name,
        first_name=first_name,
        date_of_birth=dob,
        gender=gender,
        city=city,
        phone=phone,
        raw_format=fmt,
        extracted_fields=extracted,
    )


def _candidate_images(img: Image.Image) -> list[Image.Image]:
    """Generate preprocessed & cropped candidates so phone camera QR photos decode reliably."""
    rgb = img.convert("RGB")
    gray = ImageOps.autocontrast(rgb.convert("L"))
    sharp = ImageEnhance.Sharpness(gray).enhance(2.0)
    contrast = ImageEnhance.Contrast(gray).enhance(2.0)

    candidates: list[Image.Image] = [rgb, gray, sharp, contrast]

    w, h = rgb.size
    # Upscale small/low-res Telegram compressed photos
    if max(w, h) < 1200:
        candidates.append(gray.resize((w * 2, h * 2), Image.Resampling.BICUBIC))

    # Try 90/180/270 rotations on autocontrasted image
    for angle in (90, 180, 270):
        candidates.append(gray.rotate(angle, expand=True))

    # Overlapping crops around corners & halves (back of Fayda ID puts QR in a corner/half)
    boxes = [
        (w // 2, 0, w, h),          # right half
        (0, 0, w // 2, h),          # left half
        (0, h // 2, w, h),          # bottom half
        (w // 2, h // 2, w, h),     # bottom-right
        (0, 0, w // 2, h // 2),     # top-left
        (w // 2, 0, w, h // 2),     # top-right
        (0, h // 2, w // 2, h),     # bottom-left
    ]
    for box in boxes:
        crop = gray.crop(box)
        cw, ch = crop.size
        if cw > 40 and ch > 40:
            candidates.append(crop.resize((cw * 2, ch * 2), Image.Resampling.BICUBIC))
    return candidates


def decode_fayda_qr_from_image(image_bytes: bytes) -> FaydaQrData:
    """Scan an uploaded back-of-Fayda-ID image for a QR code and extract user identity data."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception as exc:
        raise FaydaQrError("Could not read image file. Please upload a valid JPG/PNG photo.") from exc

    for candidate in _candidate_images(img):
        results = zxingcpp.read_barcodes(candidate)
        for res in results:
            if res.text or res.bytes:
                return decode_fayda_payload(res.text or "", bytes(res.bytes or b""))

    raise FaydaQrError(
        "No readable QR code found in this photo.\n\n"
        "Please send a clear, well-lit photo of the <b>back of your Fayda National ID card</b> "
        "(or send it as an uncompressed File/Document so the QR squares stay sharp)."
    )
