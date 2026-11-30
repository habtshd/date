import re
import json
import base64

raw = "DLT:Habtemariam Delelew Ababu:V:4:G:M:A:5938467160785612:D:2003/10/28:SIGN:eyJhbGciOiJSUzI1NiJ9..Q3_ZyEfgDNBouCYlVkYKnxqHIxsIHqxMOrA5Nyon_rCwcXlx6hM4zOwLzGHlesJWjtREaI-EjEBhlyVwwS4C-45jnYhCeigvkLGdSMQrmPVzsueB-aD3x4_AoiHIZpV3NH8-LR_Ru-qLqfnKAtaav5-sw1PZcIdhyewG21BEO3-y8yUasySU6r6Y4RhM5f0UJUscDI-ALIHvtXBQOdFP1fm_5IYV1F0pl1wWkEjphcHlorYDPzjaQtEhW0yVVh8f6pai9mTZ1upPjsZk_oS4KHIx5TxCb0onaydMXZ4AQEDC7F3hFtDYzZNsy9pYygxX2eLD-MXhWJec99UK3shd2w"

print("Raw length:", len(raw))

# Parse the signature part
if ":SIGN:" in raw:
    content, sign = raw.split(":SIGN:", 1)
else:
    content, sign = raw, ""

print("Content:", content)
print("Sign length:", len(sign))
if ".." in sign:
    hdr, sig = sign.split("..", 1)
    print("Header b64:", hdr)
    hdr_bytes = base64.urlsafe_b64decode(hdr + "==")
    print("Header decoded:", hdr_bytes)
    print("Sig length:", len(sig))

# Now parse the tagged parts of content:
# DLT:Habtemariam Delelew Ababu:V:4:G:M:A:5938467160785612:D:2003/10/28
# Notice the structure:
# DLT -> Habtemariam Delelew Ababu
# V -> 4
# G -> M
# A -> 5938467160785612
# D -> 2003/10/28
