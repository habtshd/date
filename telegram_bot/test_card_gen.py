import io
import json
import zlib
import base45
import cbor2
import qrcode
from PIL import Image

# Import and test the logic
raw_fayda = "DLT:Habtemariam Delelew Ababu:V:4:G:M:A:5938467160785612:D:2003/10/28:SIGN:eyJhbGciOiJSUzI1NiJ9..Q3_ZyEfgDNBouCYlVkYKnxqHIxsIHqxMOrA5Nyon_rCwcXlx6hM4zOwLzGHlesJWjtREaI-EjEBhlyVwwS4C-45jnYhCeigvkLGdSMQrmPVzsueB-aD3x4_AoiHIZpV3NH8-LR_Ru-qLqfnKAtaav5-sw1PZcIdhyewG21BEO3-y8yUasySU6r6Y4RhM5f0UJUscDI-ALIHvtXBQOdFP1fm_5IYV1F0pl1wWkEjphcHlorYDPzjaQtEhW0yVVh8f6pai9mTZ1upPjsZk_oS4KHIx5TxCb0onaydMXZ4AQEDC7F3hFtDYzZNsy9pYygxX2eLD-MXhWJec99UK3shd2w"

# Generate QR PNG
img = qrcode.make(raw_fayda)
card = Image.new("RGB", (1000, 630), color=(240, 240, 240))
qr_resized = img.resize((320, 320))
card.paste(qr_resized, (640, 270))
buf = io.BytesIO()
card.save(buf, format="PNG")
card_bytes = buf.getvalue()
print("Card PNG bytes:", len(card_bytes))
