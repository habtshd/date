"""Tests for real Fayda back-card QR image scanning and payload decoding."""

import io
import json
import zlib

import base45
import cbor2
import pytest
import qrcode
from PIL import Image

from app.fayda_qr import FaydaQrError, decode_fayda_payload, decode_fayda_qr_from_image


def _make_qr_png(payload: str | bytes, *, rotate: int = 0) -> bytes:
    img = qrcode.make(payload).convert("RGB")
    if rotate:
        img = img.rotate(rotate, expand=True)
    # Place QR inside the bottom-right corner of a larger card image (like back of Fayda ID)
    card = Image.new("RGB", (1000, 630), color=(240, 240, 240))
    qr_resized = img.resize((320, 320))
    card.paste(qr_resized, (640, 270))
    buf = io.BytesIO()
    card.save(buf, format="PNG")
    return buf.getvalue()


def test_decode_real_fayda_json_qr_image() -> None:
    payload = json.dumps(
        {
            "fan": "8492-1920-4412",
            "fullName": "Abebe Kebede",
            "dateOfBirth": "1996-05-14",
            "gender": "M",
            "region": "Addis Ababa",
        }
    )
    png_bytes = _make_qr_png(payload)
    data = decode_fayda_qr_from_image(png_bytes)

    assert data.fayda_id == "8492-1920-4412"
    assert data.full_name == "Abebe Kebede"
    assert data.first_name == "Abebe"
    assert data.date_of_birth == "1996-05-14"
    assert data.age is not None and data.age >= 29
    assert data.gender == "MALE"
    assert data.address == "Addis Ababa"
    assert data.city == "Addis Ababa"
    assert data.raw_format == "JSON"


def test_decode_multilingual_mosip_and_compound_address() -> None:
    payload = json.dumps(
        {
            "fcn": "7788-9900-1122",
            "fullName": [
                {"language": "amh", "value": "ዳዊት መኮንን"},
                {"language": "eng", "value": "Dawit Mekonnen Tesfaye"},
            ],
            "dateOfBirth": "1995-03-10",
            "gender": [{"language": "eng", "value": "Male"}],
            "woreda": "Woreda 03",
            "subcity": "Bole",
            "region": "Addis Ababa",
        }
    )
    data = decode_fayda_payload(payload)
    assert data.full_name == "Dawit Mekonnen Tesfaye"
    assert data.age is not None and data.age >= 30
    assert data.gender == "MALE"
    assert data.address == "Woreda 03, Bole, Addis Ababa"


def test_decode_mosip_bigint_zlib_qr_image() -> None:
    inner = json.dumps(
        {
            "fcn": "9911-2233-4455-6677",
            "name": "Bethlehem Tadesse",
            "dob": "1999-08-22",
            "sex": "Female",
            "subcity": "Bole",
        }
    ).encode("utf-8")
    compressed = zlib.compress(inner)
    bigint_str = str(int.from_bytes(compressed, "big"))
    png_bytes = _make_qr_png(bigint_str, rotate=90)

    data = decode_fayda_qr_from_image(png_bytes)
    assert data.fayda_id == "9911-2233-4455-6677"
    assert data.first_name == "Bethlehem"
    assert data.gender == "FEMALE"
    assert data.date_of_birth == "1999-08-22"
    assert data.city == "Bole"
    assert data.raw_format == "MOSIP_BIGINT_JSON"


def test_decode_key_value_fayda_qr() -> None:
    raw = "FAN: 4455-6677-8899\nFull Name: Dawit Lemma\nDOB: 14/05/1995\nSex: M\nCity: Hawassa"
    data = decode_fayda_payload(raw)
    assert data.fayda_id == "4455-6677-8899"
    assert data.first_name == "Dawit"
    assert data.date_of_birth == "1995-05-14"
    assert data.gender == "MALE"
    assert data.city == "Hawassa"


def test_rejects_underage_and_blank_images() -> None:
    underage = json.dumps({"fan": "1111-2222-3333", "name": "Young", "dob": "2015-01-01", "gender": "M"})
    with pytest.raises(FaydaQrError, match="18"):
        decode_fayda_payload(underage)

    blank = Image.new("RGB", (400, 300), color=(255, 255, 255))
    buf = io.BytesIO()
    blank.save(buf, format="PNG")
    with pytest.raises(FaydaQrError, match="No readable QR code"):
        decode_fayda_qr_from_image(buf.getvalue())


def test_decode_claim169_base45_zlib_cose_cbor_qr_image() -> None:
    """Real MOSIP/Fayda Claim 169 QR format: Base45(zlib(COSE_Sign1(CWT({169: ...}))))."""
    identity_169 = {
        1: "5182903412894512",
        3: "eng",
        4: "Hanna Tesfaye Alemu",
        8: 19980514,  # Claim 169 YYYYMMDD integer
        9: 2,         # 2 = Female
        10: "Woreda 05, Kirkos, Addis Ababa",
        50: b"\x00\x01\x02biometric-bytes",
    }
    cwt_bytes = cbor2.dumps({1: "https://fayda.et", 169: identity_169})
    cose_sign1 = cbor2.CBORTag(18, [b"\xa1\x01\x27", {}, cwt_bytes, b"sig"])
    compressed = zlib.compress(cbor2.dumps(cose_sign1))
    b45_str = "NCF:" + base45.b45encode(compressed).decode("ascii")

    png_bytes = _make_qr_png(b45_str)
    data = decode_fayda_qr_from_image(png_bytes)

    assert data.raw_format == "BASE45_CBOR_CLAIM169"
    assert data.fayda_id == "5182903412894512"
    assert data.full_name == "Hanna Tesfaye Alemu"
    assert data.first_name == "Hanna"
    assert data.date_of_birth == "1998-05-14"
    assert data.age is not None and data.age >= 27
    assert data.gender == "FEMALE"
    assert data.address == "Woreda 05, Kirkos, Addis Ababa"
