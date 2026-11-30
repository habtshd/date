import re

def parse_tagged_fayda_payload(raw: str) -> tuple[dict[str, str], str]:
    """Parse colon-tagged Fayda ID string format into raw tag-value dict and detached signature."""
    s = raw.strip()
    sign = ""
    if ":SIGN:" in s:
        content, sign = s.split(":SIGN:", 1)
    elif s.startswith("SIGN:"):
        content, sign = "", s[5:]
    else:
        content = s

    # Regex matches any tag sequence like `^TAG:`, `:TAG:` where TAG is 1-10 uppercase/alphanumeric chars
    # followed by `:`
    # We can find all tag positions
    tag_matches = list(re.finditer(r"(?:^|:)([A-Za-z0-9_-]{1,10}):", content))
    fields: dict[str, str] = {}
    if tag_matches:
        for i, match in enumerate(tag_matches):
            tag = match.group(1)
            val_start = match.end()
            val_end = tag_matches[i + 1].start() if i + 1 < len(tag_matches) else len(content)
            val = content[val_start:val_end].strip()
            fields[tag] = val
    if sign:
        fields["SIGN"] = sign
    return fields, sign

test_raw = "DLT:Habtemariam Delelew Ababu:V:4:G:M:A:5938467160785612:D:2003/10/28:NAT:Ethiopian:LOC:Addis Ababa:SIGN:eyJhbGciOiJSUzI1NiJ9..Q3_ZyEfg"
fields, sign = parse_tagged_fayda_payload(test_raw)
print("Fields:", fields)
print("Sign:", sign)
