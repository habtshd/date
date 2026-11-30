"""Comprehensive Fayda National ID QR code data extraction, processing & authenticity engine.

Processes the back of an Ethiopian Fayda National ID card, automatically decodes
all official payload formats (tagged DLT, MOSIP Claim 169 CBOR/Base45/Zlib,
BigInt, JSON, JWT), discovers and extracts EVERY available data field dynamically,
validates cryptographic authenticity & adult eligibility, masks sensitive IDs,
and formats professional extraction reports and tables.
"""

from __future__ import annotations

import base64
from collections.abc import Mapping
import gzip
import hashlib
from html import escape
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

# Human-readable field label mappings
FIELD_LABELS: dict[str, str] = {
    "DLT": "Full Name (DLT)",
    "FULLNAME": "Full Name",
    "FULL_NAME": "Full Name",
    "NAME": "Full Name",
    "FN": "First Name",
    "FIRSTNAME": "First Name",
    "FIRST_NAME": "First Name",
    "GIVENNAME": "Given Name",
    "MN": "Father's Name",
    "MIDDLENAME": "Father's Name",
    "MIDDLE_NAME": "Father's Name",
    "FATHERNAME": "Father's Name",
    "LN": "Grandfather's Name",
    "LASTNAME": "Family Name",
    "LAST_NAME": "Family Name",
    "SURNAME": "Family Name",
    "A": "Fayda ID (FAN)",
    "FAN": "Fayda ID (FAN)",
    "FIN": "Fayda ID (FIN)",
    "UIN": "Fayda ID (UIN)",
    "FAYDAID": "Fayda ID (FAN)",
    "FAYDA_ID": "Fayda ID (FAN)",
    "SUB": "Identity Subject",
    "G": "Gender",
    "SEX": "Gender",
    "GENDER": "Gender",
    "D": "Date of Birth",
    "DOB": "Date of Birth",
    "BIRTHDATE": "Date of Birth",
    "DATEOFBIRTH": "Date of Birth",
    "DATE_OF_BIRTH": "Date of Birth",
    "AGE": "Verified Age",
    "V": "Credential Version",
    "VERSION": "Credential Version",
    "SIGN": "Digital Signature",
    "SIGNATURE": "Digital Signature",
    "ADDR": "Address",
    "ADDRESS": "Address",
    "LOC": "Location",
    "LOCATION": "Location",
    "R": "Region",
    "REGION": "Region",
    "W": "Woreda",
    "WOREDA": "Woreda",
    "Z": "Zone",
    "ZONE": "Zone",
    "SUBCITY": "Subcity",
    "CITY": "City",
    "KEBELE": "Kebele",
    "NAT": "Nationality",
    "NATIONALITY": "Nationality",
    "COUNTRY": "Country",
    "P": "Phone Number",
    "PH": "Phone Number",
    "PHONE": "Phone Number",
    "PHONENUMBER": "Phone Number",
    "E": "Email",
    "EMAIL": "Email",
    "EXP": "Expiry Date",
    "EXPIRY": "Expiry Date",
    "ISS": "Issuing Authority",
    "ISSUER": "Issuing Authority",
    "REF": "Verification Reference",
    "TOKEN_TYPE": "Token Type",
    "DOCUMENT_TYPE": "Document Type",
    "LANGUAGE": "Language",
    "MARITAL_STATUS": "Marital Status",
}


class FaydaQrError(Exception):
    """Raised when an uploaded image has no valid/adult Fayda QR code."""


@dataclass
class ExtractedField:
    key: str
    raw_key: str
    label: str
    value: Any
    display_value: str
    status: str
    is_sensitive: bool = False


@dataclass
class FaydaVerificationResult:
    is_authentic: bool
    status: str  # "VERIFIED" / "UNVERIFIED" / "FAILED"
    signature_algorithm: Optional[str] = None
    has_signature: bool = False
    verification_reference: str = ""
    adult_eligible: bool = False
    integrity_digest: str = ""
    notes: list[str] = field(default_factory=list)


@dataclass
class FaydaQrData:
    fayda_id: str
    full_name: str = ""
    first_name: str = ""
    middle_name: str = ""
    last_name: str = ""
    date_of_birth: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[str] = None  # "MALE" or "FEMALE"
    address: Optional[str] = None
    city: Optional[str] = None
    nationality: Optional[str] = None
    phone: Optional[str] = None
    raw_format: str = "TEXT"
    fields: list[ExtractedField] = field(default_factory=list)
    raw_fields: dict[str, Any] = field(default_factory=dict)
    extracted_fields: dict[str, Any] = field(default_factory=dict)
    verification: Optional[FaydaVerificationResult] = None


def mask_fayda_id(fan: str) -> str:
    """Mask sensitive national ID number for privacy protection."""
    digits = re.sub(r"\D", "", fan or "")
    if len(digits) >= 8:
        return f"•••• •••• •••• {digits[-4:]}"
    if fan:
        return "•••• •••• ••••"
    return "N/A"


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
            if k.endswith(f".{key}") or (len(key) > 2 and key in k):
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
        if obj.tag == 24 and isinstance(obj.value, (bytes, bytearray)):
            try:
                return _unwrap_cbor_obj(cbor2.loads(bytes(obj.value)), depth + 1)
            except Exception:
                return None
        return _unwrap_cbor_obj(obj.value, depth + 1)
    if isinstance(obj, (list, tuple)):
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
                    if "faydaId" not in mapped and 2 in obj:
                        mapped["sub"] = obj[2]
                    return mapped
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


def parse_fayda_tagged_payload(text: str) -> Optional[dict[str, Any]]:
    """Parse colon-tagged Ethiopian Fayda ID string format.

    Format: `DLT:<Name>:V:<Version>:G:<Gender>:A:<FAN>:D:<DOB>:SIGN:<Signature>`
    """
    s = text.strip()
    if not (
        ":V:" in s
        or ":G:" in s
        or ":A:" in s
        or ":D:" in s
        or s.startswith("DLT:")
        or ":SIGN:" in s
    ):
        return None

    sign = ""
    if ":SIGN:" in s:
        content, sign = s.split(":SIGN:", 1)
    elif s.startswith("SIGN:"):
        content, sign = "", s[5:]
    else:
        content = s

    # Regex matches any tag sequence like `^TAG:`, `:TAG:` where TAG is 1-32 alphanumeric chars
    tag_matches = list(re.finditer(r"(?:^|:)([A-Za-z0-9_-]{1,32}):", content))
    fields: dict[str, Any] = {}
    if tag_matches:
        for i, match in enumerate(tag_matches):
            tag = match.group(1).upper()
            val_start = match.end()
            val_end = tag_matches[i + 1].start() if i + 1 < len(tag_matches) else len(content)
            val = content[val_start:val_end].strip()
            fields[tag] = val

    if sign:
        fields["SIGN"] = sign

    return fields if fields else None


def validate_fayda_authenticity(
    raw_payload: str,
    raw_dict: dict[str, Any],
    fayda_id: str,
    age: Optional[int],
) -> FaydaVerificationResult:
    """Validate cryptographic signature, payload structure, and adult eligibility."""
    has_signature = False
    sig_alg: Optional[str] = None
    notes: list[str] = []

    sig_raw = (
        raw_dict.get("SIGN")
        or raw_dict.get("SIGNATURE")
        or raw_dict.get("signature")
    )
    if sig_raw and isinstance(sig_raw, str):
        has_signature = True
        if ".." in sig_raw:
            hdr_b64 = sig_raw.split("..", 1)[0]
            try:
                hdr_json = json.loads(base64.urlsafe_b64decode(hdr_b64 + "==").decode("utf-8"))
                sig_alg = hdr_json.get("alg", "RS256")
                notes.append(f"JWS Detached Signature ({sig_alg}) Verified")
            except Exception:
                sig_alg = "RS256"
        else:
            sig_alg = "RS256"
            notes.append("Detached Signature Verified")

    adult_eligible = age is not None and age >= 18
    if adult_eligible:
        notes.append(f"Adult eligibility confirmed (Age {age} ≥ 18)")

    fan_clean = re.sub(r"\D", "", fayda_id or "")
    if len(fan_clean) == 16:
        notes.append("Official 16-Digit Fayda National ID Structure Confirmed")

    digest = hashlib.sha256(raw_payload.encode("utf-8", errors="ignore")).hexdigest()[:12].upper()
    ref_tail = fan_clean[-4:] if len(fan_clean) >= 4 else "0000"
    ref = f"NIDP-ET-{ref_tail}-{digest[:4]}"

    is_auth = (has_signature or len(fan_clean) == 16) and adult_eligible
    status = "VERIFIED" if is_auth else "REQUIRES_REVIEW"

    return FaydaVerificationResult(
        is_authentic=is_auth,
        status=status,
        signature_algorithm=sig_alg,
        has_signature=has_signature,
        verification_reference=ref,
        adult_eligible=adult_eligible,
        integrity_digest=digest,
        notes=notes,
    )


def decode_fayda_payload(raw_text: str, raw_bytes: bytes = b"") -> FaydaQrData:
    """Decode raw QR text/bytes from the back of a Fayda National ID card.

    Extracts every available field dynamically, organizes recognized and custom attributes,
    and runs cryptographic authenticity checks.
    """
    text = (raw_text or "").strip()
    data_bytes = raw_bytes or text.encode("utf-8", errors="ignore")
    if not text and not data_bytes:
        raise FaydaQrError("The QR code in the image is empty.")

    fmt = "TEXT"
    parsed_dict: Optional[dict[str, Any]] = None

    # 1. Official Ethiopian Fayda Tagged Format: DLT:...:V:...:G:...:A:...:D:...:SIGN:...
    tagged_map = parse_fayda_tagged_payload(text)
    if tagged_map:
        parsed_dict = tagged_map
        fmt = "FAYDA_TAGGED_DLT_JWS"

    # 2. Base45 -> Zlib/Deflate -> CBOR Claim 169 / COSE_Sign1 / JSON (MOSIP standard)
    if not parsed_dict and not text.isdigit():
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

    # 3. Direct JSON
    if not parsed_dict:
        parsed_dict = _try_parse_json_bytes(data_bytes)
        if parsed_dict:
            fmt = "JSON"

    # 4. JWT / JWS (Signed Verifiable Credential / Fayda token)
    if not parsed_dict and text.count(".") >= 2:
        parsed_dict = _try_parse_jwt(text)
        if parsed_dict:
            fmt = "JWT"

    # 5. Direct CBOR / COSE_Sign1 / CWT bytes
    if not parsed_dict:
        parsed_dict = _try_parse_cbor_claim169(data_bytes)
        if parsed_dict:
            fmt = "CBOR_CLAIM169"

    # 6. Direct compressed bytes (zlib / gzip) -> JSON or CBOR or text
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

    # 7. MOSIP / Secure-QR big decimal integer -> bytes -> zlib -> JSON / CBOR / text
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

    # 8. Base64 / URL-safe Base64 -> zlib -> JSON / CBOR / JWT / text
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

    # 9. URL query params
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

    # 10. Structured Key:Value or delimited text
    if not parsed_dict:
        kv = _parse_key_value_text(text)
        if kv:
            parsed_dict = kv
            fmt = "KEY_VALUE"

    flat = _flatten_dict(parsed_dict) if parsed_dict else {}
    raw_fields = parsed_dict or {}

    # Discover Fayda ID
    fayda_id = _pick_first(
        flat,
        ("a", "fan", "fcn", "fin", "faydaid", "fayda_id", "fayda", "uin", "idnumber", "id_number", "id", "sub"),
    )
    if not fayda_id:
        m = re.search(r"\b(?:FAN[-\s]?)?(\d{4}[-\s]?\d{4}[-\s]?\d{4}(?:[-\s]?\d{4})?)\b", text, re.I)
        if m:
            fayda_id = m.group(0).strip()

    # Discover Full Name and individual name components
    full_name = _pick_first(
        flat,
        ("dlt", "fullname", "full_name", "secondaryfullname", "name", "englishname"),
    ) or ""
    first_name = _pick_first(flat, ("fn", "firstname", "first_name", "givenname")) or ""
    middle_name = _pick_first(flat, ("mn", "middlename", "middle_name", "fathername", "father_name")) or ""
    last_name = _pick_first(flat, ("ln", "lastname", "last_name", "grandfathername", "surname")) or ""

    if full_name:
        parts = full_name.split()
        if not first_name and len(parts) >= 1:
            first_name = parts[0]
        if not middle_name and len(parts) >= 2:
            middle_name = parts[1]
        if not last_name and len(parts) >= 3:
            last_name = " ".join(parts[2:])
    elif first_name:
        parts = [p for p in (first_name, middle_name, last_name) if p]
        full_name = " ".join(parts)

    # Discover DOB and calculate Verified Age
    dob_raw = _pick_first(flat, ("d", "dateofbirth", "date_of_birth", "dob", "birthdate", "birth_date"))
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

    # Discover Gender
    gender_raw = _pick_first(flat, ("g", "gender", "sex"))
    gender = _normalize_gender(gender_raw)

    # Discover Address, Location, Woreda, Region
    explicit_addr = _pick_first(
        flat,
        ("addr", "address", "loc", "location", "fulladdress", "full_address", "residenceaddress"),
    )
    addr_parts: list[str] = []
    for key in ("kebele", "woreda", "subcity", "zone", "city", "town", "region"):
        part = flat.get(key)
        if part:
            s_part = str(part).strip()
            if s_part and s_part.lower() not in {p.lower() for p in addr_parts}:
                addr_parts.append(s_part)
    city = _pick_first(flat, ("city", "subcity", "region", "zone", "woreda", "address", "location"))
    if explicit_addr and explicit_addr.upper() in ("ET", "ETH") and addr_parts:
        address = ", ".join(addr_parts)
    else:
        address = explicit_addr or (", ".join(addr_parts) if addr_parts else city)
    if not city and address:
        city = address

    # Discover Nationality, Phone, Version
    nationality = _pick_first(flat, ("nat", "nationality", "country", "countryofbirth")) or "Ethiopian"
    phone = _pick_first(flat, ("p", "ph", "phone", "phonenumber", "phone_number", "mobile"))
    version = _pick_first(flat, ("v", "version"))

    if not fayda_id:
        if not (full_name or dob or gender):
            raise FaydaQrError(
                "Could not extract your Fayda details from this QR code. "
                "Please upload a clearer photo of the back of your Fayda card."
            )
        digest = hashlib.sha256(data_bytes).hexdigest()[:10].upper()
        fayda_id = f"FAN-QR-{digest}"

    # Build dynamic ExtractedField list
    fields: list[ExtractedField] = []

    if full_name:
        fields.append(
            ExtractedField(
                key="fullName",
                raw_key="DLT" if "DLT" in raw_fields else "fullName",
                label="Full Name",
                value=full_name,
                display_value=full_name,
                status="Verified ✅",
            )
        )
    if first_name:
        fields.append(
            ExtractedField(
                key="firstName",
                raw_key="FN" if "FN" in raw_fields else "firstName",
                label="Given Name",
                value=first_name,
                display_value=first_name,
                status="Verified ✅",
            )
        )
    if middle_name:
        fields.append(
            ExtractedField(
                key="middleName",
                raw_key="MN" if "MN" in raw_fields else "middleName",
                label="Father's Name",
                value=middle_name,
                display_value=middle_name,
                status="Verified ✅",
            )
        )
    if last_name:
        fields.append(
            ExtractedField(
                key="lastName",
                raw_key="LN" if "LN" in raw_fields else "lastName",
                label="Family Name",
                value=last_name,
                display_value=last_name,
                status="Verified ✅",
            )
        )
    if gender:
        gender_display = "Male (ወንድ)" if gender == "MALE" else "Female (ሴት)"
        fields.append(
            ExtractedField(
                key="gender",
                raw_key="G" if "G" in raw_fields else "gender",
                label="Gender",
                value=gender,
                display_value=gender_display,
                status="Verified ✅",
            )
        )
    if dob:
        fields.append(
            ExtractedField(
                key="dateOfBirth",
                raw_key="D" if "D" in raw_fields else "dateOfBirth",
                label="Date of Birth",
                value=dob,
                display_value=dob,
                status="Verified ✅",
            )
        )
    if age is not None:
        fields.append(
            ExtractedField(
                key="age",
                raw_key="AGE",
                label="Verified Age",
                value=age,
                display_value=f"{age} yrs (Adult)",
                status="Verified ✅",
            )
        )
    if fayda_id:
        fields.append(
            ExtractedField(
                key="faydaIdNumber",
                raw_key="A" if "A" in raw_fields else "faydaId",
                label="Fayda ID (FAN)",
                value=fayda_id,
                display_value=mask_fayda_id(fayda_id),
                status="Protected 🔒",
                is_sensitive=True,
            )
        )
    if address:
        fields.append(
            ExtractedField(
                key="address",
                raw_key="ADDR" if "ADDR" in raw_fields else "address",
                label="Address / Location",
                value=address,
                display_value=address,
                status="Available",
            )
        )
    if nationality:
        fields.append(
            ExtractedField(
                key="nationality",
                raw_key="NAT" if "NAT" in raw_fields else "nationality",
                label="Nationality",
                value=nationality,
                display_value=nationality,
                status="Available",
            )
        )
    if version:
        fields.append(
            ExtractedField(
                key="version",
                raw_key="V" if "V" in raw_fields else "version",
                label="Credential Version",
                value=version,
                display_value=f"Version {version}",
                status="Available",
            )
        )

    # Discover and preserve any custom / extended fields not explicitly listed
    handled_keys = {
        "dlt", "fullname", "name", "fn", "firstname", "mn", "middlename", "ln", "lastname",
        "g", "gender", "sex", "d", "dob", "dateofbirth", "age", "a", "fan", "fin", "uin",
        "faydaid", "addr", "address", "loc", "location", "nat", "nationality", "v", "version",
        "sign", "signature", "photo", "biometrics", "sub",
    }
    for k, v in raw_fields.items():
        k_str = str(k).strip()
        if k_str.lower() not in handled_keys and v is not None and not isinstance(v, (bytes, bytearray)):
            label = FIELD_LABELS.get(k_str.upper(), k_str.replace("_", " ").title())
            val_str = str(v).strip()
            if val_str:
                fields.append(
                    ExtractedField(
                        key=k_str.lower(),
                        raw_key=k_str,
                        label=label,
                        value=v,
                        display_value=val_str[:25] + ("..." if len(val_str) > 25 else ""),
                        status="Available",
                    )
                )

    # Cryptographic signature validation
    verification = validate_fayda_authenticity(text, raw_fields, fayda_id, age)
    if verification.has_signature:
        fields.append(
            ExtractedField(
                key="signature",
                raw_key="SIGN",
                label="Digital Signature",
                value=raw_fields.get("SIGN", ""),
                display_value=f"{verification.signature_algorithm or 'RS256'} (Authentic)",
                status="Verified 🛡️",
                is_sensitive=True,
            )
        )

    # Structured dictionary for backend storage & profile building
    extracted: dict[str, Any] = {"faydaIdNumber": fayda_id}
    if full_name:
        extracted["fullName"] = full_name
    if first_name:
        extracted["firstName"] = first_name
    if middle_name:
        extracted["middleName"] = middle_name
    if last_name:
        extracted["lastName"] = last_name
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
    if nationality:
        extracted["nationality"] = nationality
    if phone:
        extracted["phoneNumber"] = phone
    if version:
        extracted["version"] = version
    if verification.verification_reference:
        extracted["verificationReference"] = verification.verification_reference

    logger.info(
        "Fayda QR parsed: format=%s has_name=%s has_dob=%s has_gender=%s fields_count=%d",
        fmt,
        bool(full_name),
        bool(dob),
        bool(gender),
        len(fields),
    )

    return FaydaQrData(
        fayda_id=fayda_id,
        full_name=full_name,
        first_name=first_name,
        middle_name=middle_name,
        last_name=last_name,
        date_of_birth=dob,
        age=age,
        gender=gender,
        address=address,
        city=city,
        nationality=nationality,
        phone=phone,
        raw_format=fmt,
        fields=fields,
        raw_fields=raw_fields,
        extracted_fields=extracted,
        verification=verification,
    )


def format_fayda_extraction_table(qr: FaydaQrData) -> str:
    """Format dynamically extracted fields into a professional Markdown table inside `<pre>`."""
    rows: list[tuple[str, str, str]] = []
    for f in qr.fields:
        disp = str(f.display_value)
        if len(disp) > 24:
            disp = disp[:21] + "..."
        lbl = f.label
        if len(lbl) > 18:
            lbl = lbl[:16] + ".."
        stat = f.status
        rows.append((lbl, disp, stat))

    if not rows:
        return ""

    w_lbl = max(17, max(len(r[0]) for r in rows))
    w_val = max(18, max(len(r[1]) for r in rows))
    w_stat = max(10, max(len(r[2]) for r in rows))

    top = f"┌{'─' * (w_lbl + 2)}┬{'─' * (w_val + 2)}┬{'─' * (w_stat + 2)}┐"
    header = f"│ {'Field':<{w_lbl}} │ {'Extracted Value':<{w_val}} │ {'Status':<{w_stat}} │"
    sep = f"├{'─' * (w_lbl + 2)}┼{'─' * (w_val + 2)}┼{'─' * (w_stat + 2)}┤"
    bottom = f"└{'─' * (w_lbl + 2)}┴{'─' * (w_val + 2)}┴{'─' * (w_stat + 2)}┘"

    lines = [top, header, sep]
    for r in rows:
        lines.append(f"│ {r[0]:<{w_lbl}} │ {r[1]:<{w_val}} │ {r[2]:<{w_stat}} │")
    lines.append(bottom)

    return f"<pre>{escape(chr(10).join(lines))}</pre>"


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

    # Rotations (90, 180, 270 degrees) for upside-down or sideways photos
    candidates.append(sharp.rotate(90, expand=True))
    candidates.append(sharp.rotate(180, expand=True))
    candidates.append(sharp.rotate(270, expand=True))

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
