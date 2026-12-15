# 藍天＋陽光的展示渲染：Blender -b --python beauty.py -- <in.glb|in.blend> <out.png> <az> <el> [fit] [yaw_deg] [env]
#   座標：+y 是機首（前），az 0＝從正前方看、180＝正後方、270＝正左側；el 正值從上往下看、負值仰視。
#   fit：相機距離比例（越小越近、透視越強）；yaw：整台模型繞 z 轉幾度（俯視要機首朝右時用 90）。
#   環境變數：TARGET="x,y,z" 對準該點做近拍（此時 fit 是距離比例）；CLAY=1 全換淺灰素模；NOSHADOW=1 關陰影。
#   SUN=7.0 陽光強度（預設 3.6）；SUN_ROT="傾角,方位" 指定陽光方向（對齊參考照的光向，方位 90＝太陽在右翼側）；
#   LIGHT=sky（預設）用冷藍天空＋亮地面照亮機身，LIGHT=hdr 改回內附庭院環境圖（偏暖）。env 參數是照亮機身的環境光強度（v25 用 0.45、v26 定為 0.42）。
#   對齊照片相機（v26）：LENS=焦距 mm（預設 70）、ROLL=相機繞視線滾轉度數、WORLD_ROLL=1 天空與太陽跟著滾轉（＝飛機在世界裡側傾）。
#   量測輔助：PROJ_PTS="x,y,z;..." 印出 3D 點在輸出圖上的像素；PICK="px,py;..." 印出該像素從相機打到的物件與材質；QUICK=1 低取樣半解析度。
#   其他：LOOK='AgX - ...' 反差風格；ZENITH="r,g,b" 天頂色；GROUND="r,g,b" 地面色（只照亮機身，不改鏡頭背景）。
#   ⚠️ TARGET 不要和 yaw 一起用（模型轉了、TARGET 沒轉，會拍歪）；要轉向就先用 yaw 0 拍，再用 PIL 旋轉圖片。
#   所有路徑都給絕對路徑（blender -b 的工作目錄不可靠）。
import bpy, sys, math
from mathutils import Vector, Quaternion
a = sys.argv[sys.argv.index('--') + 1:]
SRC, OUT, AZ, EL = a[0], a[1], float(a[2]), float(a[3]); FIT = float(a[4]) if len(a) > 4 else 0.9
YAW = float(a[5]) if len(a) > 5 else 0.0
ENV = float(a[6]) if len(a) > 6 else 0.3                    # 內附環境光強度（只給反光與補光）
if SRC.endswith('.blend'):                                  # 直接讀 .blend：程序材質才保得住（GLB 會遺失）
    bpy.ops.wm.open_mainfile(filepath=SRC)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.gltf(filepath=SRC)
objs = [o for o in bpy.context.scene.objects if o.type == 'MESH']
if YAW:
    from mathutils import Matrix
    R = Matrix.Rotation(math.radians(YAW), 4, 'Z')
    for o in [o for o in bpy.context.scene.objects if o.parent is None]: o.matrix_world = R @ o.matrix_world
bpy.context.view_layer.update()
lo = Vector((1e9,) * 3); hi = Vector((-1e9,) * 3)
for o in objs:
    for c in o.bound_box:
        w = o.matrix_world @ Vector(c); lo = Vector(map(min, lo, w)); hi = Vector(map(max, hi, w))
ctr = (lo + hi) / 2; rad = (hi - lo).length / 2
import os
if os.environ.get('TARGET'):                                 # 近拍：TARGET="x,y,z" 對準該點，FIT 當成相機距離比例
    ctr = Vector(tuple(float(v) for v in os.environ['TARGET'].split(',')))
sc = bpy.context.scene; sc.render.engine = 'CYCLES'; sc.cycles.samples = 128; sc.cycles.device = 'GPU'
try:
    pr = bpy.context.preferences.addons['cycles'].preferences; pr.compute_device_type = 'METAL'; pr.get_devices()
    for d in pr.devices: d.use = True
except Exception: pass
sc.render.resolution_x, sc.render.resolution_y = 1600, 1000; sc.view_settings.view_transform = 'AgX'; sc.view_settings.exposure = -0.8
if os.environ.get('LOOK'): sc.view_settings.look = os.environ['LOOK']   # v26：例 'AgX - Medium High Contrast'（對照片的反差）
w = bpy.data.worlds.new('sky'); sc.world = w; w.use_nodes = True; nt = w.node_tree
bg = nt.nodes['Background']; tc = nt.nodes.new('ShaderNodeTexCoord'); sx = nt.nodes.new('ShaderNodeSeparateXYZ')
cr = nt.nodes.new('ShaderNodeValToRGB'); E = cr.color_ramp.elements; E[0].color = (0.42, 0.34, 0.24, 1); E[0].position = 0.25; E[1].color = (0.12, 0.25, 0.52, 1); E[1].position = 0.75
mid = E.new(0.5); mid.color = (0.72, 0.72, 0.72, 1)
mp = nt.nodes.new('ShaderNodeMapRange'); mp.inputs['From Min'].default_value = -1.0
wrot = nt.nodes.new('ShaderNodeVectorRotate'); wrot.rotation_type = 'EULER_XYZ'   # v26 WORLD_ROLL：天空跟著相機滾轉一起轉
nt.links.new(tc.outputs['Generated'], wrot.inputs['Vector']); nt.links.new(wrot.outputs['Vector'], sx.inputs[0]); nt.links.new(sx.outputs['Z'], mp.inputs['Value']); nt.links.new(mp.outputs['Result'], cr.inputs['Fac']); nt.links.new(cr.outputs['Color'], bg.inputs['Color'])
bg.inputs['Strength'].default_value = 1.0
import glob
hdr = glob.glob('/Applications/Blender.app/Contents/Resources/*/datafiles/studiolights/world/courtyard.exr')
if hdr:                                                     # Blender 內附環境光：只給反光與補光，鏡頭看到的仍是漸層背景
    env = nt.nodes.new('ShaderNodeTexEnvironment'); env.image = bpy.data.images.load(hdr[0])
    bg2 = nt.nodes.new('ShaderNodeBackground'); bg2.inputs['Strength'].default_value = ENV
    lp = nt.nodes.new('ShaderNodeLightPath'); mx = nt.nodes.new('ShaderNodeMixShader')
    out = nt.nodes['World Output']
    if os.environ.get('LIGHT', 'sky') == 'sky':           # v25 材質輪美編：內附環境光偏暖土褐 ⇒ 改冷藍天空＋暗灰地面（只照亮機身，鏡頭看到的背景不變）
        sr = nt.nodes.new('ShaderNodeValToRGB'); SE = sr.color_ramp.elements
        SE[0].position = 0.42; SE[0].color = (*(float(c) for c in os.environ.get('GROUND', '0.90,0.94,1.0').split(',')), 1)   # v25 四審：外傾垂尾外側面與機腹法線朝下，只照得到地面 ⇒ 地面反光要像跑道／沙漠那麼亮（陽光 7×反照率 0.3÷π≈0.67；乘補光 0.45 後約 0.42）
        SE[1].position = 1.0; SE[1].color = (*(float(c) for c in os.environ.get('ZENITH', '0.10,0.28,0.82').split(',')), 1)   # 天頂藍（v25 二審～五審這行被前一行的註解吃掉，天頂一直是預設白色）
        hz = SE.new(0.52); hz.color = (0.42, 0.53, 0.72, 1)   # v25 二審：天空藍更飽和，暗部才偏藏青
        nt.links.new(mp.outputs['Result'], sr.inputs['Fac']); nt.links.new(sr.outputs['Color'], bg2.inputs['Color'])
    else:
        nt.links.new(env.outputs['Color'], bg2.inputs['Color'])
    nt.links.new(lp.outputs['Is Camera Ray'], mx.inputs['Fac'])
    nt.links.new(bg2.outputs['Background'], mx.inputs[1]); nt.links.new(bg.outputs['Background'], mx.inputs[2])
    nt.links.new(mx.outputs['Shader'], out.inputs['Surface'])
if os.environ.get('CLAY'):                                   # 素模：全部換成淺灰霧面，分辨破面與陰影
    cm = bpy.data.materials.new('clay'); cm.use_nodes = True
    pb = cm.node_tree.nodes['Principled BSDF']; pb.inputs['Base Color'].default_value = (0.55, 0.55, 0.55, 1); pb.inputs['Roughness'].default_value = 0.8
    bpy.context.view_layer.material_override = cm
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN')); sc.collection.objects.link(sun)
sun.data.use_shadow = not os.environ.get('NOSHADOW'); sun.data.energy = float(os.environ.get('SUN', 3.6)); sun.data.color = (1.0, 0.93, 0.84)
# v26 一審：受光面偏暖灰、陰影面吃天空藍，才拉得開冷暖反差（舊 1.0／0.96／0.90）。二審兩套圖時下一行被這段註解吃掉（太陽視角退回預設約 0.5°）
sun.data.angle = math.radians(1.5)
sun.rotation_euler = (math.radians(38 if EL >= -8 else 180 - 38), 0, math.radians(AZ + 60))
if os.environ.get('SUN_ROT'):                                # 對照特定照片的光向：SUN_ROT="傾角,方位"（度；方位 90＝太陽在右翼側）
    _t, _z = (float(v) for v in os.environ['SUN_ROT'].split(',')); sun.rotation_euler = (math.radians(_t), 0, math.radians(_z))   # 仰視：太陽從下方照（像真機照片那樣側傾受光）
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam; cam.data.lens = float(os.environ.get('LENS', 70))   # v26：對照片透視用 LENS（mm）
d = rad / math.tan(cam.data.angle / 2) * FIT; az, el = math.radians(AZ), math.radians(EL)
cam.location = ctr + Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el))) * d
cam.rotation_euler = (ctr - cam.location).to_track_quat('-Z', 'Y').to_euler()
if os.environ.get('ROLL'):                                   # v26：相機繞視線滾轉（度），對照片的機體傾斜
    _q0 = cam.rotation_euler.to_quaternion()
    cam.rotation_euler = (_q0 @ Quaternion((0, 0, 1), math.radians(float(os.environ['ROLL'])))).to_euler()
    if os.environ.get('WORLD_ROLL'):                         # 拍照的人相機是水平的、飛機在側傾 ⇒ 天空與太陽跟著相機一起轉
        _R = cam.rotation_euler.to_quaternion() @ _q0.inverted()
        wrot.inputs['Rotation'].default_value = _R.inverted().to_euler('XYZ')
        sun.rotation_euler = (_R @ sun.rotation_euler.to_quaternion()).to_euler()
if os.environ.get('PROJ_PTS'):                               # v26：印出世界座標點在輸出圖上的像素（對照片量測區用）
    from bpy_extras.object_utils import world_to_camera_view
    bpy.context.view_layer.update()
    for _p in os.environ['PROJ_PTS'].split(';'):
        _v = world_to_camera_view(sc, cam, Vector(tuple(float(c) for c in _p.split(','))))
        print('PROJ', _p, round(_v.x * sc.render.resolution_x, 1), round((1 - _v.y) * sc.render.resolution_y, 1))
if os.environ.get('PICK'):                                   # v26：PICK="x,y;x,y" 印出該像素從相機打到的物件與材質（查「這塊是什麼」）
    bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get()
    fr = [cam.matrix_world @ v for v in cam.data.view_frame(scene=sc)]   # 右上、右下、左下、左上
    for _p in os.environ['PICK'].split(';'):
        _x, _y = (float(c) for c in _p.split(',')); u, v = _x / sc.render.resolution_x, _y / sc.render.resolution_y
        top = fr[3].lerp(fr[0], u); bot = fr[2].lerp(fr[1], u); tgt = top.lerp(bot, v)
        hit, loc, nrm, idx, ob, _m = sc.ray_cast(dg, cam.location, (tgt - cam.location).normalized())
        mn = ob.data.materials[ob.data.polygons[idx].material_index].name if hit and ob.data.materials else None
        print('PICK', _p, ob.name if hit else None, mn, tuple(round(c, 2) for c in loc) if hit else None, tuple(round(c, 2) for c in nrm) if hit else None)
if os.environ.get('QUICK'):                                  # 快速預覽：低取樣、半解析度
    sc.cycles.samples = 16; sc.render.resolution_percentage = 50
sc.render.filepath = OUT; bpy.ops.render.render(write_still=True)
