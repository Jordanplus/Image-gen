"""不用遊戲引擎，直接把 GLB 畫成 8 個航向的檢查圖（方向校正、瑕疵初看用；正式觀感仍要在遊戲裡截圖）。

    .venv/bin/python scripts/render_views.py model.glb out.png [--yaw=180] [--albedo=調色後.png] [--size=320] [--elev=30]

慣例（與 The-Age-of-Exploration 的 `tools/qa/sailing_3d_capture.gd --ship_model_yaw` 相同，找到的 yaw 可以直接沿用）：
- 鏡頭在南方上空往北看（俯角 --elev 度）；航向 h：0 ＝ 往北（船尾朝鏡頭）、90 ＝ 往東（船頭朝右）、180 ＝ 往南（船頭朝鏡頭）；
- 模型繞垂直軸轉 −(h + yaw) 度（Godot 的 rotation.y）。
⇒ 找 yaw：0 度那格要看到船尾、90 度那格船頭朝右。TRELLIS 輸出的「前方」沒有固定規則，每個模型都要看一次（實測有差 90、180 度的）。

畫法：正交投影、畫家演算法（由遠到近畫三角形）、每個三角形取貼圖中心一點的顏色 × 雙面 Lambert（光從鏡頭後上方來）。
1.7 萬面一格約 0.3 秒。
"""
import io
import json
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from glbmesh import Glb  # noqa: E402


def base_color(g: Glb) -> Image.Image:
    j = g.j
    tex = j["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    t = j["textures"][tex]
    src = t.get("source", t.get("extensions", {}).get("EXT_texture_webp", {}).get("source"))
    bv = j["bufferViews"][j["images"][src]["bufferView"]]
    o = g.off + bv.get("byteOffset", 0)
    return Image.open(io.BytesIO(bytes(g.b[o:o + bv["byteLength"]]))).convert("RGB")


def main() -> None:
    src, dst = sys.argv[1], sys.argv[2]
    opt = {a.split("=")[0]: a.split("=", 1)[1] for a in sys.argv[3:] if "=" in a}
    yaw = float(opt.get("--yaw", "180"))
    size = int(opt.get("--size", "320"))
    elev = np.radians(float(opt.get("--elev", "30")))
    g = Glb(src)
    P, _, UV, I = g.arrays()
    tex = Image.open(opt["--albedo"]).convert("RGB") if "--albedo" in opt else base_color(g)
    T = np.asarray(tex).astype(np.float32) / 255.0
    H, W = T.shape[:2]
    P = P - np.array([(P[:, 0].min() + P[:, 0].max()) / 2, P[:, 1].min(), (P[:, 2].min() + P[:, 2].max()) / 2])
    uvc = UV[I].mean(1)
    col = T[np.clip((uvc[:, 1] * H).astype(int), 0, H - 1), np.clip((uvc[:, 0] * W).astype(int), 0, W - 1)]
    view = np.array([0.0, -np.sin(elev), -np.cos(elev)])     # 鏡頭往北、往下看
    up = np.array([0.0, np.cos(elev), -np.sin(elev)])
    to_light = np.array([-0.35, 1.05, 1.0]) / np.linalg.norm([-0.35, 1.05, 1.0])
    extent = np.abs(P).max() * 1.15
    sheet = Image.new("RGB", (size * 4, size * 2 + 24), (24, 34, 44))
    ImageDraw.Draw(sheet).text((6, size * 2 + 6), f"{src.rsplit('/', 1)[-1]}  yaw={yaw:g}  (0=north, stern to camera; 90=east, bow right)", fill=(230, 230, 230))
    for k in range(8):
        h = k * 45.0
        a = -np.radians(h + yaw)
        R = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
        Q = P @ R.T
        n = np.cross(Q[I[:, 1]] - Q[I[:, 0]], Q[I[:, 2]] - Q[I[:, 0]])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        shade = 0.35 + 0.65 * np.abs(n @ to_light)
        c = np.clip(col * shade[:, None], 0, 1)
        sx = Q[:, 0] / extent * (size * 0.5) + size * 0.5
        sy = size * 0.62 - (Q @ up) / extent * (size * 0.5)
        depth = (Q @ view)[I].mean(1)
        img = Image.new("RGB", (size, size), (40, 70, 110))
        d = ImageDraw.Draw(img)
        for f in np.argsort(-depth):   # 遠的先畫
            tri = I[f]
            d.polygon([(sx[v], sy[v]) for v in tri], fill=tuple((c[f] * 255).astype(int)))
        ImageDraw.Draw(img).text((6, 6), f"h={h:g}", fill=(255, 90, 90))
        sheet.paste(img, ((k % 4) * size, (k // 4) * size))
    sheet.save(dst)
    print(dst)


if __name__ == "__main__":
    main()
