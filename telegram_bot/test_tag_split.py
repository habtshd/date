import re

raw = "DLT:Habtemariam Delelew Ababu:V:4:G:M:A:5938467160785612:D:2003/10/28:SIGN:eyJhbGciOiJSUzI1NiJ9..Q3_ZyEfg"

# Split SIGN first if present
if ":SIGN:" in raw:
    content, sign = raw.split(":SIGN:", 1)
else:
    content, sign = raw, ""

# Parse tag:value sequences
# Known tags in Fayda or general tags:
# DLT, V, G, A, D, ADDR, NAT, LOC, R, W, Z, FN, MN, LN, PHONE, PH, P, EXP, ISS, REF, FIN, FAN, UIN
tags = ["DLT", "V", "G", "A", "D", "ADDR", "NAT", "LOC", "R", "W", "Z", "FN", "MN", "LN", "PHONE", "PH", "P", "EXP", "ISS", "REF", "FIN", "FAN", "UIN"]
pattern = r"(?:^|:)(?=" + "|".join(tags) + r":)"
tokens = [t for t in re.split(pattern, content) if t]
print("Tokens:", tokens)
fields = {}
for tok in tokens:
    if ":" in tok:
        k, v = tok.split(":", 1)
        fields[k] = v
print("Parsed fields:", fields)
if sign:
    fields["SIGN"] = sign
print("All fields:", fields)
