# 美編第二輪：
# - 認帆要加幾何條件：只有模型上「高於船殼」的三角形所在的貼圖區才算帆（carrack 船殼白斑、dhow 艙頂被刷成帆布色的成因）。
# - 帆布色 (0.86, 0.80, 0.70)，以「乘上去」的方式保留原圖明暗（布紋、髒污）；亮度維持第二輪水準。
# - 船殼一律壓暗、偏褐（不只 carrack）；壓暗倍數依原本亮度自動算，本來就深的 fuchuan 不會被壓成黑的。
# - --nocross：帆上的紋章（carrack 碎掉的紅十字）先抹成乾淨帆布。
# python3 recolor3.py model.glb albedo.png out.png [--nocross] [--brown=0.80]
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from glbmesh import Glb
glb, src, dst = sys.argv[1], sys.argv[2], sys.argv[3]
opt = {x.split("=")[0]: (x.split("=")[1] if "=" in x else "1") for x in sys.argv[4:] if x.startswith("--")}
a = np.asarray(Image.open(src).convert("RGB")).astype(np.float32) / 255.0
H, W = a.shape[:2]
g = Glb(glb); P, N, UV, I = g.arrays()
yn = (P[:, 1] - P[:, 1].min()) / np.ptp(P[:, 1])
high = Image.new("L", (W, H), 0); d = ImageDraw.Draw(high)
for t in I[yn[I].mean(1) > float(opt.get("--low", "0.33"))]:
    d.polygon([(UV[v, 0] * W, UV[v, 1] * H) for v in t], fill=255)
high = np.asarray(high.filter(ImageFilter.MaxFilter(3))).astype(np.float32) / 255.0
def ss(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1); return t * t * (3 - 2 * t)
L = a @ np.array([0.299, 0.587, 0.114], np.float32)
S = (a.max(2) - a.min(2)) / np.maximum(a.max(2), 1e-4)
grey = 1 - ss(0.16, 0.32, S)
w = ss(0.50, 0.66, L) * grey * high
if "--sailtris" in opt:   # trim_sails2.py 認出、整塊轉開的那幾面帆：整塊都是帆（包括貼圖上落在陰影裡的部分）
    m = Image.new("L", (W, H), 0); dm = ImageDraw.Draw(m)
    for t in np.load(opt["--sailtris"]):
        dm.polygon([(u * W, v * H) for u, v in t], fill=255)
    w = np.maximum(w, np.asarray(m.filter(ImageFilter.MinFilter(3))).astype(np.float32) / 255.0)
near = np.asarray(Image.fromarray((w * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(7))).astype(np.float32) / 255.0
w = np.maximum(w, near * grey * 0.95)                       # 帆面上的細繩線
Lb = np.asarray(Image.fromarray((L * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))).astype(np.float32) / 255.0
if "--nocross" in opt:
    wide = np.asarray(Image.fromarray((w * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(21))).astype(np.float32) / 255.0
    red = ss(1.15, 1.35, a[..., 0] / np.maximum(a[..., 1], 1e-3))
    mark = wide * high * np.maximum(red, (L < 0.45) * 1.0) * (wide > 0.5)
    mark = np.asarray(Image.fromarray((np.clip(mark, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))).astype(np.float32) / 255.0 * high
    w = np.maximum(w, mark)
    Lb = np.where(mark > 0.5, np.asarray(Image.fromarray((L * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(15))).astype(np.float32) / 255.0, Lb)
# 美編第三輪：「乘上去」把原圖烤在帆上的大塊陰影、髒污也帶進來 ⇒ 帆看起來髒、破。
# 先去掉低頻明暗（減掉大半徑模糊、只在帆內平均），只留細紋，對比壓到約 35%。
shade_src = np.where(w > 0.5, np.maximum(L, Lb * 0.9), L)
def blur(x, r=12):
    from scipy.ndimage import gaussian_filter
    return gaussian_filter(x.astype(np.float32), r)
wb = np.clip(w, 0, 1)
low = blur(shade_src * wb) / np.maximum(blur(wb), 1e-3)
shade = np.clip(1.0 + 0.35 * (shade_src - low) / 0.15, 0.82, 1.06)
canvas = np.array([0.88, 0.80, 0.66], np.float32) * float(opt.get("--gain", "0.60"))
sail = canvas[None, None, :] * shade[..., None]
# 船殼：目標平均亮度＝carrack 第二輪（原圖 x0.62）被美編判「可接受」的明度；只壓不提亮。--k= 直接指定倍數
hull_m = w < 0.2
k = float(opt["--k"]) if "--k" in opt else float(np.clip(float(opt.get("--target", "0.155")) / max(float(L[hull_m].mean()), 1e-3), 0.5, 1.0))
print("船殼原平均亮度 %.3f" % float(L[hull_m].mean()))
brown = float(opt.get("--brown", "0.80"))
hull = a * k * np.array([1.10, 0.95, brown], np.float32)
out = hull * (1 - w[..., None]) + sail * w[..., None]
Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)).save(dst)
print(dst, "帆 %.1f%%" % (100 * (w > 0.5).mean()), "船殼壓暗 x%.2f" % k)
