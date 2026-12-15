"""把模型轉到固定座標、清掉沒用到的頂點，遊戲裡就不必再處理 yaw 與對位。

    .venv/bin/python scripts/canonicalize.py in.glb out.glb --yaw=90 [--height=原模型高]

輸出：船頭朝 −Z、右舷 +X、外框底部中心在原點；長度單位＝ --height（預設＝這個模型自己的高度）⇒ 高 = 1。
帆船先跑 strip_above_deck 再跑這支時，要傳**原模型（含 AI 帆）**的高度：船身與程式帆裝才共用同一個單位，
而且外框中心與底部也要用原模型的（這支以輸入的全部頂點算外框；strip 後頂點都還在，所以外框不變）。
退化三角形與沒被引用的頂點都丟掉；材質不帶貼圖（遊戲裡另外套底色貼圖）。
"""
import sys

import numpy as np

sys.path.insert(0, __file__.rsplit('/', 1)[0])
from glbmesh import Glb  # noqa: E402
from shipframe import frame, write_glb  # noqa: E402

src, dst = sys.argv[1], sys.argv[2]
opt = {a.split('=')[0]: a.split('=', 1)[1] for a in sys.argv[3:] if '=' in a}
g = Glb(src)
P, N, UV, I = g.arrays()
u, v, side, origin, R = frame(P, float(opt.get('--yaw', '180')))
H = float(opt.get('--height', np.ptp(P[:, 1])))
I = I[np.array([len(set(t)) == 3 for t in I])]
used = np.unique(I.ravel())
remap = -np.ones(len(P), np.int64)
remap[used] = np.arange(len(used))
with open(dst, 'wb') as fh:
    fh.write(write_glb(((P[used] - origin) @ R.T) / H, N[used] @ R.T, UV[used], remap[I]))
print(dst, f'{len(used)} 頂點、{len(I)} 三角形（單位：高 {H:.4f} = 1）')
