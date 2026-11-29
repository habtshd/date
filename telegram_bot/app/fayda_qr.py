"""Real Fayda National ID back-card QR code scanner & payload decoder."""

from __future__ import annotations

import base64
from collections.abc import Mapping
import gzip
import hashlib
import io
import json
import logging
import re
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

import base45
import cbor2
from PIL import Image, ImageEnhance, ImageOps
import zxingcpp

logger = logging.getLogger(__name__)

# MOSIP Claim 169 integer key mappings (IANA CWT claim 169: identity-data)
CLAIM_169_KEYS: dict[int, str] = {
    1: "faydaId",
    2: "version",
    3: "language",
    4: "fullName",
    5: "firstName",
    6: "middleName",
    7: "lastName",
    8: "dateOfBirth",
    9: "gender",
    10: "address",
    11: "email",
    12: "phoneNumber",
    13: "nationality",
    14: "maritalStatus",
    15: "guardian",
    17: "secondaryFullName",
    18: "secondaryLanguage",
    19: "locationCode",
    20: "legalStatus",
    21: "countryOfBirth",
}
_BIOMETRIC_CBOR_KEYS = set(range(50, 70)) | {16}
_BASE45_PREFIXES = ("HC1:", "NC1:", "NCF:", "FAYDA:", "MOSIP:")


class FaydaQrError(Exception):
    """Raised when an uploaded image has no valid/adult Fayda QR code."""


@dataclass
class FaydaQrData:
    fayda_id: str
    full_name: str = ""
    first_name: str = ""
    date_of_birth: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[str] = None  # "MALE" or "FEMALE"
    address: Optional[str] = None
    city: Optional[str] = None
    phone: Optional[str] = None
    raw_format: str = "TEXT"
    extracted_fields: dict[str, Any] = field(default_factory=dict)


def _normalize_gender(val: Any) -> Optional[str]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        if int(val) == 1:
            return "MALE"
        if int(val) == 2:
            return "FEMALE"
        return None
    s = str(val).strip().upper()
    if s in ("1", "M", "MALE", "MAN", "BOY", "ወንድ", "ወ"):
        return "MALE"
    if s in ("2", "F", "FEMALE", "WOMAN", "GIRL", "ሴት", "ሴ"):
        return "FEMALE"
    return None


def _normalize_dob(val: Any) -> Optional[str]:
    if val is None:
        return None
    raw = str(val).strip()
    if not raw:
        return None
    # Claim 169 uses YYYYMMDD integer or 8-digit string (e.g. 19880102)
    digits_only = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", raw)
    if digits_only:
        try:
            dt = datetime.strptime(raw, "%Y%m%d").date()
            if 1900 <= dt.year <= date.today().year:
                return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y.%m.%d", "%d.%m.%Y"):
        try:
            dt = datetime.strptime(raw[:10], fmt).date()
            if 1900 <= dt.year <= date.today().year:
                return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", raw)
    if m:
        try:
            dt = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if 1900 <= dt.year <= date.today().year:
                return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass
    m2 = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", raw)
    if m2:
        d, mo, y = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
        for candidate in ((y, mo, d), (y, d, mo)):
            try:
                dt = date(*candidate)
                if 1900 <= dt.year <= date.today().year:
                    return dt.strftime("%Y-%m-%d")
            except ValueError:
                continue
    return None


def _calc_age_from_dob(dob_iso: Optional[str]) -> Optional[int]:
    if not dob_iso:
        return None
    try:
        dob = datetime.strptime(dob_iso, "%Y-%m-%d").date()
    except ValueError:
        return None
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def _check_adult(dob_iso: Optional[str]) -> Optional[int]:
    age = _calc_age_from_dob(dob_iso)
    if age is not None and age < 18:
        raise FaydaQrError(
            "According to the Fayda QR code, you must be at least 18 years old to register."
        )
    return age


def _flatten_dict(d: Mapping[Any, Any], out: dict[str, Any] | None = None) -> dict[str, Any]:
    if out is None:
        out = {}
    for k, v in d.items():
        if isinstance(v, (bytes, bytearray)):
            continue
        k_str = str(k).lower()
        if isinstance(v, Mapping):
            _flatten_dict(v, out)
        elif isinstance(v, (list, tuple)) and v and isinstance(v[0], Mapping):
            # W3C VC / MOSIP multilingual array e.g. [{"language": "amh", ...}, {"language": "eng", "value": "Abebe"}]
            chosen = next(
                (
                    item
                    for item in v
                    if isinstance(item, Mapping)
                    and str(item.get("language") or item.get("lang") or "").lower().startswith("en")
                    and (item.get("value") or item.get("text"))
                ),
                None,
            ) or v[0]
            val = chosen.get("value") or chosen.get("text")
            if val is not None and not isinstance(val, (bytes, bytearray)):
                out[k_str] = val
        elif v is not None and str(v).strip() != "":
            out[k_str] = v
    return out


def _pick_first(flat: dict[str, Any], keys: tuple[str, ...]) -> Optional[str]:
    for key in keys:
        if key in flat:
            s = str(flat[key]).strip()
            if s:
                return s
    for key in keys:
        for k, v in flat.items():
            if k.endswith(f".{key}") or key in k:
                s = str(v).strip()
                if s:
                    return s
    return None


def _try_decompress(raw_bytes: bytes) -> Optional[bytes]:
    if not raw_bytes:
        return None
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
            # Handle JSON wrapped inside a binary header/trailer
            start = txt.find("{")
            end = txt.rfind("}")
            if 0 <= start < end and (end - start) >= 10:
                snippet = txt[start : end + 1]
                obj = json.loads(snippet)
                if isinstance(obj, dict):
                    return obj
        except Exception:
            pass
    return None


def _try_parse_jwt(text: str) -> Optional[dict[str, Any]]:
    candidate = text.strip()
    if "." not in candidate:
        return None
    # Handle JWS possibly preceded by binary/text prefix by finding JWT-like eyJ... token
    m = re.search(r"([A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]*)", candidate)
    token = m.group(1) if m else candidate
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
        decoded = base64.urlsafe_b64decode(payload_b64)
        dec_unzip = _try_decompress(decoded) or decoded
        return _try_parse_json_bytes(dec_unzip) or _try_parse_cbor_claim169(dec_unzip)
    except Exception:
        return None


def _map_claim169_dict(raw_map: Mapping[Any, Any]) -> dict[str, Any]:
    mapped: dict[str, Any] = {}
    for k, v in raw_map.items():
        if isinstance(k, int):
            if k in _BIOMETRIC_CBOR_KEYS:
                continue
            name = CLAIM_169_KEYS.get(k)
            if name and not isinstance(v, (bytes, bytearray)):
                mapped[name] = v
        elif isinstance(k, str):
            if k.isdigit() and int(k) in CLAIM_169_KEYS:
                if int(k) in _BIOMETRIC_CBOR_KEYS:
                    continue
                if not isinstance(v, (bytes, bytearray)):
                    mapped[CLAIM_169_KEYS[int(k)]] = v
            elif not isinstance(v, (bytes, bytearray)):
                mapped[k] = v
    return mapped


def _unwrap_cbor_obj(obj: Any, depth: int = 0) -> Optional[dict[str, Any]]:
    if depth > 6 or obj is None:
        return None
    if isinstance(obj, cbor2.CBORTag):
        # COSE_Sign1 (18), COSE_Sign (98), CWT (61), embedded CBOR (24)
        if obj.tag == 24 and isinstance(obj.value, (bytes, bytearray)):
            try:
                return _unwrap_cbor_obj(cbor2.loads(bytes(obj.value)), depth + 1)
            except Exception:
                return None
        return _unwrap_cbor_obj(obj.value, depth + 1)
    if isinstance(obj, (list, tuple)):
        # COSE_Sign1 is [protected_bstr, unprotected_map, payload_bstr, signature_bstr]
        if len(obj) == 4 and isinstance(obj[2], (bytes, bytearray)):
            payload_bytes = _try_decompress(bytes(obj[2])) or bytes(obj[2])
            try:
                inner = cbor2.loads(payload_bytes)
                res = _unwrap_cbor_obj(inner, depth + 1)
                if res:
                    return res
            except Exception:
                res_json = _try_parse_json_bytes(payload_bytes)
                if res_json:
                    return res_json
        for item in obj:
            if isinstance(item, (Mapping, cbor2.CBORTag, list, tuple)):
                res = _unwrap_cbor_obj(item, depth + 1)
                if res:
                    return res
        return None
    if isinstance(obj, Mapping):
        # Look for CWT claim 169 ("identity-data")
        for key169 in (169, "169", "identity-data", "identity_data"):
            if key169 in obj:
                inner_169 = obj[key169]
                if isinstance(inner_169, (bytes, bytearray)):
                    dec_169 = _try_decompress(bytes(inner_169)) or bytes(inner_169)
                    try:
                        inner_169 = cbor2.loads(dec_169)
                    except Exception:
                        inner_169 = _try_parse_json_bytes(dec_169)
                if isinstance(inner_169, Mapping):
                    mapped = _map_claim169_dict(inner_169)
                    # Preserve CWT issuer/sub if ID missing
                    if "faydaId" not in mapped and 2 in obj:
                        mapped["sub"] = obj[2]
                    return mapped
        # Fallback: direct CBOR map with Claim 169 integer keys or string keys
        mapped_direct = _map_claim169_dict(obj)
        if mapped_direct:
            return mapped_direct
    return None


def _try_parse_cbor_claim169(raw_bytes: bytes) -> Optional[dict[str, Any]]:
    if not raw_bytes:
        return None
    try:
        loaded = cbor2.loads(raw_bytes)
    except Exception:
        return None
    return _unwrap_cbor_obj(loaded)


def _try_decode_base45_candidates(text: str) -> Optional[bytes]:
    candidates = [text.strip()]
    upper = text.strip().upper()
    for prefix in _BASE45_PREFIXES:
        if upper.startswith(prefix):
            candidates.insert(0, text.strip()[len(prefix) :].strip())
    # Also handle unknown 2-6 letter prefix like "NCF:" / "ET1:"
    m = re.match(r"^[A-Za-z0-9]{2,6}:(.+)$", text.strip(), re.S)
    if m:
        candidates.append(m.group(1).strip())
    for cand in candidates:
        if not cand or len(cand) < 8:
            continue
        try:
            return base45.b45decode(cand)
        except Exception:
            continue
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

    # 0. Base45 -> Zlib/Deflate -> CBOR Claim 169 / COSE_Sign1 / JSON (MOSIP & Fayda standard)
    if not text.isdigit():
        b45_raw = _try_decode_base45_candidates(text)
        if b45_raw:
            dec = _try_decompress(b45_raw) or b45_raw
            parsed_dict = _try_parse_cbor_claim169(dec)
            if parsed_dict:
                fmt = "BASE45_CBOR_CLAIM169"
            else:
                parsed_dict = _try_parse_json_bytes(dec)
                if parsed_dict:
                    fmt = "BASE45_JSON"
                else:
                    decoded_txt = dec.decode("utf-8", errors="ignore").strip()
                    kv_b45 = _parse_key_value_text(decoded_txt)
                    if kv_b45:
                        parsed_dict = kv_b45
                        fmt = "BASE45_KEY_VALUE"

    # 1. Direct JSON
    if not parsed_dict:
        parsed_dict = _try_parse_json_bytes(data_bytes)
        if parsed_dict:
            fmt = "JSON"

    # 2. JWT / JWS (Signed Verifiable Credential / Fayda token)
    if not parsed_dict and text.count(".") >= 2:
        parsed_dict = _try_parse_jwt(text)
        if parsed_dict:
            fmt = "JWT"

    # 3. Direct CBOR / COSE_Sign1 / CWT bytes
    if not parsed_dict:
        parsed_dict = _try_parse_cbor_claim169(data_bytes)
        if parsed_dict:
            fmt = "CBOR_CLAIM169"

    # 4. Direct compressed bytes (zlib / gzip) -> JSON or CBOR or text
    if not parsed_dict:
        dec = _try_decompress(data_bytes)
        if dec:
            parsed_dict = _try_parse_json_bytes(dec)
            if parsed_dict:
                fmt = "ZLIB_JSON"
            else:
                parsed_dict = _try_parse_cbor_claim169(dec)
                if parsed_dict:
                    fmt = "ZLIB_CBOR_CLAIM169"
                else:
                    text = dec.decode("utf-8", errors="replace")
                    fmt = "ZLIB_TEXT"

    # 5. MOSIP / Secure-QR big decimal integer -> bytes -> zlib -> JSON / CBOR / text
    if not parsed_dict and text.isdigit() and len(text) > 30:
        try:
            num = int(text)
            n_bytes = num.to_bytes((num.bit_length() + 7) // 8, "big")
            dec = _try_decompress(n_bytes) or n_bytes
            parsed_dict = _try_parse_json_bytes(dec)
            if parsed_dict:
                fmt = "MOSIP_BIGINT_JSON"
            else:
                parsed_dict = _try_parse_cbor_claim169(dec)
                if parsed_dict:
                    fmt = "MOSIP_BIGINT_CBOR"
                else:
                    text = dec.decode("utf-8", errors="replace")
                    fmt = "MOSIP_BIGINT_TEXT"
        except Exception:
            pass

    # 6. Base64 / URL-safe Base64 -> zlib -> JSON / CBOR / JWT / text
    if not parsed_dict and re.fullmatch(r"[A-Za-z0-9+/=_\r\n-]{20,}", text):
        try:
            compact = re.sub(r"\s+", "", text)
            padded = compact + "=" * (-len(compact) % 4)
            b64_bytes = base64.urlsafe_b64decode(padded)
            dec = _try_decompress(b64_bytes) or b64_bytes
            parsed_dict = _try_parse_json_bytes(dec)
            if parsed_dict:
                fmt = "BASE64_JSON"
            else:
                parsed_dict = _try_parse_cbor_claim169(dec)
                if parsed_dict:
                    fmt = "BASE64_CBOR_CLAIM169"
                else:
                    decoded_txt = dec.decode("utf-8", errors="ignore").strip()
                    jwt_inner = _try_parse_jwt(decoded_txt)
                    if jwt_inner:
                        parsed_dict = jwt_inner
                        fmt = "BASE64_JWT"
                    elif any(c.isalnum() for c in decoded_txt):
                        text = decoded_txt
                        fmt = "BASE64_TEXT"
        except Exception:
            pass

    # 7. URL query params (and recursively decode nested payload/data/qr/vc params if present)
    if not parsed_dict and text.lower().startswith(("http://", "https://")):
        u = urlparse(text)
        qs = parse_qs(u.query)
        if qs:
            nested_val = next(
                (qs[k][0] for k in ("data", "payload", "qr", "vc", "token", "cwt") if qs.get(k)),
                None,
            )
            if nested_val and len(nested_val) > 12:
                try:
                    return decode_fayda_payload(nested_val)
                except FaydaQrError:
                    pass
            parsed_dict = {k: v[0] for k, v in qs.items() if v}
            fmt = "URL_PARAMS"
        else:
            path_tail = u.path.strip("/").split("/")[-1]
            if path_tail:
                parsed_dict = {"fan": path_tail, "verificationUrl": text}
                fmt = "URL"

    # 8. Structured Key:Value or delimited text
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
        m = re.search(r"\b(?:FAN[-\s]?)?(\d{4}[-\s]?\d{4}[-\s]?\d{4}(?:[-\s]?\d{4})?)\b", text, re.I)
        if m:
            fayda_id = m.group(0).strip()

    full_name = _pick_first(
        flat,
        ("fullname", "full_name", "secondaryfullname", "name", "englishname"),
    ) or ""
    first_name = _pick_first(flat, ("firstname", "first_name", "givenname")) or ""
    middle_name = _pick_first(flat, ("middlename", "middle_name", "fathername", "father_name")) or ""
    last_name = _pick_first(flat, ("lastname", "last_name", "grandfathername", "surname")) or ""
    if not full_name:
        parts = [p for p in (first_name, middle_name, last_name) if p]
        full_name = " ".join(parts)
    if not first_name and full_name:
        first_name = full_name.split()[0]

    dob_raw = _pick_first(flat, ("dateofbirth", "date_of_birth", "dob", "birthdate", "birth_date"))
    dob = _normalize_dob(dob_raw)
    age = _check_adult(dob)
    if age is None:
        age_raw = _pick_first(flat, ("age",))
        if age_raw and age_raw.isdigit():
            parsed_age = int(age_raw)
            if parsed_age < 18:
                raise FaydaQrError(
                    "According to the Fayda QR code, you must be at least 18 years old to register."
                )
            age = parsed_age

    gender_raw = _pick_first(flat, ("gender", "sex"))
    gender = _normalize_gender(gender_raw)

    explicit_addr = _pick_first(
        flat,
        ("address", "fulladdress", "full_address", "residenceaddress", "location", "nationality"),
    )
    addr_parts: list[str] = []
    for key in ("kebele", "woreda", "subcity", "zone", "city", "town", "region"):
        part = _pick_first(flat, (key,))
        if part and part.lower() not in {p.lower() for p in addr_parts}:
            addr_parts.append(part)
    city = _pick_first(flat, ("city", "subcity", "region", "zone", "woreda", "address", "location"))
    # Avoid treating bare country code like "ET" as full address if structured parts exist
    if explicit_addr and explicit_addr.upper() in ("ET", "ETH") and addr_parts:
        address = ", ".join(addr_parts)
    else:
        address = explicit_addr or (", ".join(addr_parts) if addr_parts else city)
    if not city and address:
        city = address

    phone = _pick_first(flat, ("phone", "phonenumber", "phone_number", "mobile"))

    if not fayda_id:
        if not (full_name or dob or gender):
            raise FaydaQrError(
                "Could not extract your Fayda details from this QR code. "
                "Please upload a clearer photo of the back of your Fayda card."
            )
        digest = hashlib.sha256(data_bytes).hexdigest()[:10].upper()
        fayda_id = f"FAN-QR-{digest}"

    logger.info(
        "Fayda QR parsed: format=%s has_name=%s has_dob=%s has_gender=%s has_addr=%s",
        fmt,
        bool(full_name),
        bool(dob),
        bool(gender),
        bool(address),
    )

    extracted: dict[str, Any] = {"faydaIdNumber": fayda_id}
    if full_name:
        extracted["fullName"] = full_name
    if first_name:
        extracted["firstName"] = first_name
    if dob:
        extracted["dateOfBirth"] = dob
    if age is not None:
        extracted["age"] = age
    if gender:
        extracted["gender"] = gender
    if address:
        extracted["address"] = address
    if city:
        extracted["city"] = city
    if phone:
        extracted["phoneNumber"] = phone

    return FaydaQrData(
        fayda_id=fayda_id,
        full_name=full_name,
        first_name=first_name,
        date_of_birth=dob,
        age=age,
        gender=gender,
        address=address,
        city=city,
        phone=phone,
        raw_format=fmt,
        extracted_fields=extracted,
    )


def _candidate_images(img: Image.Image) -> list[Image.Image]:
    """Generate preprocessed & cropped candidates so high-density phone camera Fayda QR photos decode."""
    oriented = ImageOps.exif_transpose(img) or img
    rgb = oriented.convert("RGB")
    gray = ImageOps.autocontrast(rgb.convert("L"))
    sharp = ImageEnhance.Sharpness(gray).enhance(2.4)
    contrast = ImageEnhance.Contrast(sharp).enhance(1.8)

    candidates: list[Image.Image] = [rgb, gray, sharp, contrast]

    w, h = rgb.size
    if max(w, h) < 1600:
        candidates.append(sharp.resize((w * 2, h * 2), Image.Resampling.BICUBIC))

    # Overlapping crops (corners, halves, and center) upscaled for high-density Claim 169 QR codes
    boxes = [
        (w // 2, 0, w, h),
        (0, 0, w // 2, h),
        (0, h // 2, w, h),
        (w // 2, h // 2, w, h),
        (0, 0, w // 2, h // 2),
        (w // 2, 0, w, h // 2),
        (0, h // 2, w // 2, h),
        (w // 4, h // 4, (3 * w) // 4, (3 * h) // 4),
    ]
    for box in boxes:
        crop = sharp.crop(box)
        cw, ch = crop.size
        if cw > 40 and ch > 40:
            scale = 3 if max(cw, ch) < 500 else 2
            candidates.append(crop.resize((cw * scale, ch * scale), Image.Resampling.BICUBIC))
    return candidates


def decode_fayda_qr_from_image(image_bytes: bytes) -> FaydaQrData:
    """Scan an uploaded back-of-Fayda-ID image for a QR code and extract user identity data."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception as exc:
        raise FaydaQrError("Could not read image file. Please upload a valid JPG/PNG photo.") from exc

    binarizers = (zxingcpp.Binarizer.LocalAverage, zxingcpp.Binarizer.GlobalHistogram)
    candidates = _candidate_images(img)

    for binarizer in binarizers:
        for candidate in candidates:
            results = zxingcpp.read_barcodes(
                candidate,
                formats=zxingcpp.BarcodeFormat.QRCode,
                try_rotate=True,
                try_invert=True,
                try_downscale=True,
                binarizer=binarizer,
            )
            for res in results:
                if res.text or res.bytes:
                    return decode_fayda_payload(res.text or "", bytes(res.bytes or b""))

    raise FaydaQrError(
        "No readable QR code found in this photo.\n\n"
        "Please send a sharp, glare-free photo of the <b>back of your Fayda card</b> "
        "(sending as a File/Document keeps the QR sharpest)."
    )
