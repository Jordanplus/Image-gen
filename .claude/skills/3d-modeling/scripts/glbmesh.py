# GLB 讀寫小工具（單一 mesh、單一 primitive、未量化的 float）
import json, struct
import numpy as np
class Glb:
    def __init__(self, path):
        self.b = bytearray(open(path, "rb").read())
        l = struct.unpack("<I", self.b[12:16])[0]
        self.j = json.loads(self.b[20:20 + l]); self.off = 20 + l + 8
        self.prim = self.j["meshes"][0]["primitives"][0]
    def acc(self, i):
        j = self.j; a = j["accessors"][i]; bv = j["bufferViews"][a["bufferView"]]
        n = {"VEC3": 3, "VEC2": 2, "SCALAR": 1}[a["type"]]
        dt = {5126: np.float32, 5123: np.uint16, 5125: np.uint32}[a["componentType"]]
        o = self.off + bv.get("byteOffset", 0) + a.get("byteOffset", 0)
        return np.frombuffer(bytes(self.b[o:o + a["count"] * n * np.dtype(dt).itemsize]), dt).reshape(a["count"], n).copy(), o
    def arrays(self):
        P, self.po = self.acc(self.prim["attributes"]["POSITION"])
        N, self.no = self.acc(self.prim["attributes"]["NORMAL"])
        UV, _ = self.acc(self.prim["attributes"]["TEXCOORD_0"])
        I, _ = self.acc(self.prim["indices"])
        return P, N, UV, I.reshape(-1, 3).astype(np.int64)
    def save(self, path, P, N):
        b = self.b
        b[self.po:self.po + P.nbytes] = P.astype(np.float32).tobytes()
        b[self.no:self.no + N.nbytes] = N.astype(np.float32).tobytes()
        a0 = self.j["accessors"][self.prim["attributes"]["POSITION"]]
        if a0.get("min") is not None:
            a0["min"], a0["max"] = P.min(0).tolist(), P.max(0).tolist()
            l = struct.unpack("<I", b[12:16])[0]
            js = json.dumps(self.j, separators=(",", ":")).encode(); js += b" " * ((4 - len(js) % 4) % 4)
            b = bytearray(b[:12]) + struct.pack("<I", len(js)) + b[16:20] + js + b[20 + l:]
            struct.pack_into("<I", b, 8, len(b))
        open(path, "wb").write(b)
def sail_colour_weight(px):
    L = px @ np.array([0.299, 0.587, 0.114]); S = (px.max(-1) - px.min(-1)) / np.maximum(px.max(-1), 1e-4)
    return L, S
