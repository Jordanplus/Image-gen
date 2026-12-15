# 從 GLB 取出 baseColor 貼圖存成 PNG：python3 extract_albedo.py in.glb out.png
import json, struct, sys, io
from PIL import Image
b = open(sys.argv[1], "rb").read()
l = struct.unpack("<I", b[12:16])[0]
j = json.loads(b[20:20 + l])
bin_off = 20 + l + 8
tex = j["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"]
t = j["textures"][tex]
src = t.get("source", t.get("extensions", {}).get("EXT_texture_webp", {}).get("source"))
bv = j["bufferViews"][j["images"][src]["bufferView"]]
data = b[bin_off + bv.get("byteOffset", 0): bin_off + bv.get("byteOffset", 0) + bv["byteLength"]]
Image.open(io.BytesIO(data)).convert("RGB").save(sys.argv[2])
