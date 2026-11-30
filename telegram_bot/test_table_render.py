from dataclasses import dataclass, field
from typing import Any, Optional
from html import escape

@dataclass
class ExtractedField:
    key: str
    raw_key: str
    label: str
    value: Any
    display_value: str
    status: str
    is_sensitive: bool = False

def format_extraction_table(fields: list[ExtractedField]) -> str:
    # Prepare rows
    rows: list[tuple[str, str, str]] = []
    for f in fields:
        # Avoid displaying huge raw signature string in the table cell
        disp = str(f.display_value)
        if len(disp) > 22:
            disp = disp[:19] + "..."
        lbl = f.label
        if len(lbl) > 18:
            lbl = lbl[:16] + ".."
        stat = f.status
        rows.append((lbl, disp, stat))

    # Box-drawing table
    w_lbl = max(18, max(len(r[0]) for r in rows) if rows else 18)
    w_val = max(20, max(len(r[1]) for r in rows) if rows else 20)
    w_stat = max(10, max(len(r[2]) for r in rows) if rows else 10)

    top    = f"┌{'─' * (w_lbl + 2)}┬{'─' * (w_val + 2)}┬{'─' * (w_stat + 2)}┐"
    header = f"│ {'Field':<{w_lbl}} │ {'Extracted Value':<{w_val}} │ {'Status':<{w_stat}} │"
    sep    = f"├{'─' * (w_lbl + 2)}┼{'─' * (w_val + 2)}┼{'─' * (w_stat + 2)}┤"
    bottom = f"└{'─' * (w_lbl + 2)}┴{'─' * (w_val + 2)}┴{'─' * (w_stat + 2)}┘"

    line_strs = [top, header, sep]
    for r in rows:
        line_strs.append(f"│ {r[0]:<{w_lbl}} │ {r[1]:<{w_val}} │ {r[2]:<{w_stat}} │")
    line_strs.append(bottom)
    table_plain = "\n".join(line_strs)
    return f"<pre>{escape(table_plain)}</pre>"

# Test with our sample data
test_fields = [
    ExtractedField("fullName", "DLT", "Full Name", "Habtemariam Delelew Ababu", "Habtemariam Delelew Ababu", "Verified ✅"),
    ExtractedField("firstName", "FN", "First Name", "Habtemariam", "Habtemariam", "Verified ✅"),
    ExtractedField("middleName", "MN", "Father's Name", "Delelew", "Delelew", "Verified ✅"),
    ExtractedField("lastName", "LN", "Family Name", "Ababu", "Ababu", "Verified ✅"),
    ExtractedField("gender", "G", "Gender", "MALE", "Male (ወንድ)", "Verified ✅"),
    ExtractedField("dateOfBirth", "D", "Date of Birth", "2003-10-28", "2003-10-28", "Verified ✅"),
    ExtractedField("age", "AGE", "Verified Age", 22, "22 yrs (Adult)", "Verified ✅"),
    ExtractedField("faydaId", "A", "Fayda ID (FAN)", "5938467160785612", "•••• •••• •••• 5612", "Protected 🔒", True),
    ExtractedField("version", "V", "Version", "4", "Version 4", "Available"),
    ExtractedField("signature", "SIGN", "Digital Signature", "eyJhbGciOiJSUzI1NiJ9..", "RS256 (Authentic)", "Verified 🛡️"),
]

table_html = format_extraction_table(test_fields)
print(table_html)
