# 美編第四輪：caravel 桅頂的小三角旗與船身脫開（連接的細繩在減面時不見了），遊戲大小下是一顆浮空白點 ⇒ 刪掉。
# 規則：按共用位置把三角形連成塊；不是最大那塊、三角形數少於門檻、且位在船高 70% 以上的小塊，全部改成退化三角形（不畫）。
# python3 drop_floaters.py in.glb out.glb [門檻=400]
import sys, struct, json
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from glbmesh import Glb
src, dst = sys.argv[1], sys.argv[2]; lim = int(sys.argv[3]) if len(sys.argv) > 3 else 400
g = Glb(src); P, N, UV, I = g.arrays()
_, pid = np.unique(np.round(P / 1e-4).astype(np.int64), axis=0, return_inverse=True); pid = pid.ravel()
t = pid[I]
r = np.concatenate([t[:, 0], t[:, 1]]); c = np.concatenate([t[:, 1], t[:, 2]])
n = pid.max() + 1
_, lab = connected_components(coo_matrix((np.ones(len(r)), (r, c)), shape=(n, n)), directed=False)
tl = lab[t[:, 0]]
cnt = np.bincount(tl)
y = (P[:, 1] - P[:, 1].min()) / np.ptp(P[:, 1])
drop = np.zeros(len(I), bool); dropped = []
for k in np.unique(tl):
    m = tl == k
    if cnt[k] < lim and cnt[k] != cnt.max() and y[I[m]].min() > 0.70:
        drop |= m; dropped.append(int(cnt[k]))
I2 = I.copy(); I2[drop] = I2[drop][:, :1]           # 退化成同一點
prim = g.prim; a = g.j["accessors"][prim["indices"]]; bv = g.j["bufferViews"][a["bufferView"]]
o = g.off + bv.get("byteOffset", 0) + a.get("byteOffset", 0)
dt = {5123: np.uint16, 5125: np.uint32}[a["componentType"]]
g.b[o:o + I2.size * np.dtype(dt).itemsize] = I2.astype(dt).tobytes()
g.save(dst, P, N)
print(dst, "刪掉", len(dropped), "塊", sorted(dropped, reverse=True)[:12], "共", int(drop.sum()), "三角形")
