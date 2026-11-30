import glob
import os
from PIL import Image
import zxingcpp

folder = r"C:\Users\habts\.gemini\antigravity\brain\567783b9-0780-4550-a617-cbc10f15ade8\.user_uploaded"
for p in glob.glob(os.path.join(folder, "*.png")):
    print("=== File:", os.path.basename(p))
    try:
        im = Image.open(p)
        res = zxingcpp.read_barcodes(im)
        print("Barcodes:", len(res))
        for r in res:
            print("  Format:", r.format)
            print("  Text len:", len(r.text))
            print("  Bytes len:", len(r.bytes))
            print("  Text repr:", repr(r.text[:200]))
            print("  Bytes hex:", r.bytes[:50].hex())
    except Exception as e:
        print("  Error:", e)
