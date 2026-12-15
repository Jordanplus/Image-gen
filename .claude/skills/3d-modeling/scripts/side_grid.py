"""帶刻度的側視圖＋俯視圖：量甲板高度剖面、桅杆位置，並確認船頭方向（尖頭＝船頭、方形＝船尾）。

    .venv/bin/python scripts/side_grid.py model.glb out.png --yaw=90 [--albedo=貼圖.png]

上：從右舷看的側視（u 船尾 0 在左 → 船頭 1 在右；v 船底 0 → 最高 1，黃線每 0.1）。
下：只畫 v < 0.35（甲板以下）的俯視——帆會擋住船形，只看船身。**右端應該是尖頭**；不是就換 yaw。
為什麼要俯視：8 方向檢查圖在左右近乎對稱的小船上會判反（The-Age-of-Exploration 的漁船判錯過一次，一直在倒著開）。
"""
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, __file__.rsplit('/', 1)[0])
from glbmesh import Glb  # noqa: E402
from render_views import base_color  # noqa: E402
from shipframe import frame  # noqa: E402

src, dst = sys.argv[1], sys.argv[2]
opt = {a.split('=')[0]: a.split('=', 1)[1] for a in sys.argv[3:] if '=' in a}
g = Glb(src)
P, _, UV, I = g.arrays()
I = I[np.array([len(set(t)) == 3 for t in I])]          # 跳過退化三角形（strip_above_deck 的輸出）
yaw = float(opt.get('--yaw', '180'))
u, v, side, origin, R = frame(P, yaw)
tex = Image.open(opt['--albedo']).convert('RGB') if '--albedo' in opt else base_color(g)
T = np.asarray(tex).astype(np.float32) / 255
Hh, Ww = T.shape[:2]
uvc = UV[I].mean(1)
col = (T[np.clip((uvc[:, 1] * Hh).astype(int), 0, Hh - 1), np.clip((uvc[:, 0] * Ww).astype(int), 0, Ww - 1)] * 255).astype(int)
S = 800
L = float(np.ptp(((P - origin) @ R.T)[:, 2]))
ratio = float(np.ptp(P[:, 1])) / L
img = Image.new('RGB', (S, S + S // 2), (40, 70, 110))
d = ImageDraw.Draw(img)
X = 40 + u * (S - 80)
Y = S - 40 - v * (S - 80) * ratio
for t in np.argsort(side[I].mean(1)):                    # 左舷先畫、右舷後畫
    d.polygon([(X[k], Y[k]) for k in I[t]], fill=tuple(col[t]))
for k in range(11):
    x = 40 + k / 10 * (S - 80)
    d.text((x - 8, S - 30), f'{k / 10:.1f}', fill=(255, 255, 0))
    y = S - 40 - k / 10 * (S - 80) * ratio
    d.line([(0, y), (S, y)], fill=(255, 140, 0) if k % 5 == 0 else (200, 200, 0))
    d.text((2, y - 12), f'{k / 10:.1f}', fill=(255, 255, 0))
for t in np.where(v[I].max(1) < 0.35)[0]:
    d.polygon([(40 + u[k] * (S - 80), S + S // 4 + side[k] / L * (S - 80)) for k in I[t]], fill=tuple(col[t]))
d.text((6, 6), f'side view (bow right)  yaw={yaw:g}', fill=(255, 255, 255))
d.text((6, S + 6), 'top view, below v=0.35: the RIGHT end must be the pointed bow', fill=(255, 255, 255))
img.save(dst)
print(dst)
