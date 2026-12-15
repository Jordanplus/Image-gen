"""船形模型的共用座標小工具（side_grid / strip_above_deck / canonicalize 共用）。

慣例與 render_views.py 相同：找到的 yaw 讓 h=90 那格船頭朝右。
- u：船尾 0 → 船頭 1；v：船底 0 → 最高點 1；side：右舷為正（以外框中心為 0）。
- 共用座標（canonicalize 的輸出）：船頭朝 −Z、右舷 +X、外框底部中心在原點。
"""
import json
import struct

import numpy as np


def frame(P, yaw):
    """回傳 u, v, side, origin（外框底部中心）, R（轉到船頭 −Z 的旋轉，等同 Godot rotation.y = −yaw）。"""
    a = np.radians(-yaw)
    R = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    lo, hi = P.min(0), P.max(0)
    origin = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
    Q = (P - origin) @ R.T              # 船頭 −Z
    f = -Q[:, 2]
    u = (f - f.min()) / np.ptp(f)
    v = (P[:, 1] - lo[1]) / np.ptp(P[:, 1])
    return u, v, Q[:, 0], origin, R


def write_glb(P, N, UV, I):
    """最小的 glTF 2.0 位元組：一個網格（位置、法線、貼圖座標、uint32 索引）＋不帶貼圖的粗糙材質（金屬度 0）。"""
    P = P.astype(np.float32); N = N.astype(np.float32); UV = UV.astype(np.float32); I = I.astype(np.uint32).ravel()
    blobs = [P.tobytes(), N.tobytes(), UV.tobytes(), I.tobytes()]
    views, o = [], 0
    for k, b in enumerate(blobs):
        views.append({'buffer': 0, 'byteOffset': o, 'byteLength': len(b), 'target': 34963 if k == 3 else 34962})
        o += len(b)
    binbuf = b''.join(blobs)
    gl = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
          'materials': [{'pbrMetallicRoughness': {'metallicFactor': 0.0, 'roughnessFactor': 0.85}}],
          'meshes': [{'primitives': [{'attributes': {'POSITION': 0, 'NORMAL': 1, 'TEXCOORD_0': 2}, 'indices': 3, 'material': 0}]}],
          'accessors': [
              {'bufferView': 0, 'componentType': 5126, 'count': len(P), 'type': 'VEC3',
               'min': P.min(0).tolist(), 'max': P.max(0).tolist()},
              {'bufferView': 1, 'componentType': 5126, 'count': len(N), 'type': 'VEC3'},
              {'bufferView': 2, 'componentType': 5126, 'count': len(UV), 'type': 'VEC2'},
              {'bufferView': 3, 'componentType': 5125, 'count': len(I), 'type': 'SCALAR'}],
          'bufferViews': views, 'buffers': [{'byteLength': len(binbuf)}]}
    js = json.dumps(gl, separators=(',', ':')).encode()
    js += b' ' * ((4 - len(js) % 4) % 4)
    binbuf += b'\0' * ((4 - len(binbuf) % 4) % 4)
    return (struct.pack('<III', 0x46546C67, 2, 28 + len(js) + len(binbuf))
            + struct.pack('<I', len(js)) + b'JSON' + js + struct.pack('<I', len(binbuf)) + b'BIN\0' + binbuf)
