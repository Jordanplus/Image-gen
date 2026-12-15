"""帆船「只留船身」：AI 生成的帆一律和船的中線平行（某些航向會變一根細條），遊戲用的帆裝要用程式另做，所以先把甲板以上切掉。

    .venv/bin/python scripts/strip_above_deck.py in.glb out.glb --yaw=90 --cut="0:.30,.2:.24,1:.24" \\
        [--albedo=貼圖.png] [--outboard] [--stern-trim=0.12]

--cut：甲板／船樓頂的高度剖面 u:v（用 side_grid.py 的側視圖量；u 船尾 0 → 船頭 1）。任一頂點高過剖面的三角形全刪（尖刺被削平）。
--albedo：給了就連「甲板附近（剖面下 0.08 內）的帆色碎片」一起刪（亮且不飽和）。
--outboard：刪伸出船舷外的東西（槳、錨架與錨；小尺寸下像蜘蛛腳）——船身中段量半寬，照一般船形往兩端收窄當船舷
            （不用逐段百分位：端點的錨會把那一段的寬度灌大）。
--stern-trim：u 小於此值的全刪（船尾伸出的細桿）。
最後刪掉不和船身相連的小塊（< 600 三角形）。被刪的三角形改成退化三角形、頂點不動；接著交給 canonicalize.py 清掉。
"""
import sys

import numpy as np
from PIL import Image
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

sys.path.insert(0, __file__.rsplit('/', 1)[0])
from glbmesh import Glb, sail_colour_weight  # noqa: E402
from shipframe import frame  # noqa: E402

src, dst = sys.argv[1], sys.argv[2]
opt = {a.split('=')[0]: (a.split('=', 1)[1] if '=' in a else '1') for a in sys.argv[3:]}
g = Glb(src)
P, N, UV, I = g.arrays()
u, v, side, origin, R = frame(P, float(opt.get('--yaw', '180')))
cut = np.array([[float(x) for x in p.split(':')] for p in opt['--cut'].split(',')])
tu, tv = u[I].mean(1), v[I].max(1)
c = np.interp(tu, cut[:, 0], cut[:, 1])
drop = tv > c
if '--albedo' in opt:
    T = np.asarray(Image.open(opt['--albedo']).convert('RGB')).astype(np.float32) / 255
    Hh, Ww = T.shape[:2]
    uvc = UV[I].mean(1)
    L, S = sail_colour_weight(T[np.clip((uvc[:, 1] * Hh).astype(int), 0, Hh - 1), np.clip((uvc[:, 0] * Ww).astype(int), 0, Ww - 1)])
    drop |= (tv > c - 0.08) & (L > 0.36) & (S < 0.4)
if '--outboard' in opt:
    ts = np.abs(side[I]).max(1)
    tsc = np.abs(side[I].mean(1))
    h0 = np.percentile(tsc[(tu > 0.3) & (tu < 0.7) & ~drop], 75)
    drop |= ts > h0 * np.clip(1 - np.abs((tu - 0.5) / 0.55) ** 3, 0.15, 1) * 1.10 + 0.005
if '--stern-trim' in opt:
    drop |= tu < float(opt['--stern-trim'])
_, pid = np.unique(np.round(P / 1e-4).astype(np.int64), axis=0, return_inverse=True)
pid = pid.ravel()
t = pid[I[~drop]]
idx = np.where(~drop)[0]
r = np.concatenate([t[:, 0], t[:, 1]])
cc = np.concatenate([t[:, 1], t[:, 2]])
n = pid.max() + 1
_, lab = connected_components(coo_matrix((np.ones(len(r)), (r, cc)), shape=(n, n)), directed=False)
tl = lab[t[:, 0]]
drop[idx[np.bincount(tl)[tl] < 600]] = True
I2 = I.copy()
I2[drop] = I2[drop][:, :1]
a = g.j['accessors'][g.prim['indices']]
bv = g.j['bufferViews'][a['bufferView']]
o = g.off + bv.get('byteOffset', 0) + a.get('byteOffset', 0)
dt = {5123: np.uint16, 5125: np.uint32}[a['componentType']]
g.b[o:o + I2.size * np.dtype(dt).itemsize] = I2.astype(dt).tobytes()
g.save(dst, P, N)
print(dst, '刪', int(drop.sum()), '/', len(I), '個三角形')
