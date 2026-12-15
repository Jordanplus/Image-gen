# 穿模檢查：從上方（或下方）垂直打射線，找出「內層物件」的表面跑到「外層物件」表面之外的點。
#   blender -b --python poke_check.py -- <abs.blend> <外層物件名> <內層物件名> [up|down] [x0 x1 y0 y1 步距]
#   down（預設）：從上往下打，檢查內層的上表面有沒有高過外層（例：主翼從機身頂面穿出）。
#   up：從下往上打，檢查內層的下表面有沒有低過外層（例：進氣道從機腹穿出）。
#   只在兩個物件都打得到的點比較；印出比較點數、穿出點數與最嚴重的 15 點（x, y, 穿出 mm）。
#   判準：穿出點數 0 才算過。只看「有沒有比較到點」也要確認（比較點數 0 ＝ 範圍或物件名錯了，不是沒問題）。
import bpy, sys
from mathutils import Vector
from mathutils.bvhtree import BVHTree

a = sys.argv[sys.argv.index('--') + 1:]
path, outer_name, inner_name = a[0], a[1], a[2]
mode = a[3] if len(a) > 3 else 'down'
x0, x1, y0, y1, step = (float(v) for v in a[4:9]) if len(a) >= 9 else (0.0, 3.0, -11.0, 10.0, 0.02)
TOL = 0.0005

bpy.ops.wm.open_mainfile(filepath=path)
dg = bpy.context.evaluated_depsgraph_get()
outer = BVHTree.FromObject(bpy.data.objects[outer_name], dg)
inner = BVHTree.FromObject(bpy.data.objects[inner_name], dg)
sgn = -1 if mode == 'down' else 1
d = Vector((0, 0, sgn))
bad, n = [], 0
nx, ny = int((x1 - x0) / step) + 1, int((y1 - y0) / step) + 1
for i in range(ny):
    for j in range(nx):
        x, y = x0 + j * step, y0 + i * step
        o = Vector((x, y, -sgn * 50))
        ha, hb = outer.ray_cast(o, d), inner.ray_cast(o, d)
        if ha[0] is None or hb[0] is None:
            continue
        n += 1
        poke = (hb[0].z - ha[0].z) if mode == 'down' else (ha[0].z - hb[0].z)
        if poke > TOL:
            bad.append((round(x, 2), round(y, 2), round(poke * 1000, 1)))
print('POKE compared', n, 'poked', len(bad), sorted(bad, key=lambda t: -t[2])[:15])
if n == 0:
    print('⚠️ 沒有任何比較點：物件名、範圍或方向錯了，這不是「沒有穿模」')
