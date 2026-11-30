import base64
import json
import re
from datetime import date, datetime
from typing import Any, Optional
from dataclasses import dataclass, field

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
    status: str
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
    gender: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    nationality: Optional[str] = None
    phone: Optional[str] = None
    raw_format: str = "TEXT"
    fields: list[ExtractedField] = field(default_factory=list)
    raw_fields: dict[str, Any] = field(default_factory=dict)
    extracted_fields: dict[str, Any] = field(default_factory=dict)
    verification: Optional[FaydaVerificationResult] = None

# Test the tagged parser
def parse_fayda_tagged_payload(text: str) -> Optional[dict[str, Any]]:
    s = text.strip()
    if not (":V:" in s or ":G:" in s or ":A:" in s or ":D:" in s or s.startswith("DLT:") or ":SIGN:" in s):
        return None

    sign = ""
    if ":SIGN:" in s:
        content, sign = s.split(":SIGN:", 1)
    elif s.startswith("SIGN:"):
        content, sign = "", s[5:]
    else:
        content = s

    tag_matches = list(re.finditer(r"(?:^|:)([A-Za-z0-9_-]{1,10}):", content))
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

raw = "DLT:Habtemariam Delelew Ababu:V:4:G:M:A:5938467160785612:D:2003/10/28:SIGN:eyJhbGciOiJSUzI1NiJ9..Q3_ZyEfgDNBouCYlVkYKnxqHIxsIHqxMOrA5Nyon_rCwcXlx6hM4zOwLzGHlesJWjtREaI-EjEBhlyVwwS4C-45jnYhCeigvkLGdSMQrmPVzsueB-aD3x4_AoiHIZpV3NH8-LR_Ru-qLqfnKAtaav5-sw1PZcIdhyewG21BEO3-y8yUasySU6r6Y4RhM5f0UJUscDI-ALIHvtXBQOdFP1fm_5IYV1F0pl1wWkEjphcHlorYDPzjaQtEhW0yVVh8f6pai9mTZ1upPjsZk_oS4KHIx5TxCb0onaydMXZ4AQEDC7F3hFtDYzZNsy9pYygxX2eLD-MXhWJec99UK3shd2w"

parsed = parse_fayda_tagged_payload(raw)
print("Parsed:", parsed)
