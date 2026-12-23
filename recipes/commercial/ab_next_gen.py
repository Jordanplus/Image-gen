#!/usr/bin/env python3
"""遊戲資產新模型對照：klein-4B（現用）vs FLUX 3 Image Klein vs Z-Image Turbo。

考題＝The-Age-of-Exploration 實際出貨過的提示詞（從該專案的檔案直接讀，不抄一份），同提示詞、同種子、同尺寸。
每個模型開一個獨立行程，量到的峰值記憶體才不會互相污染。

需要 mflux >= 0.23（FLUX 3），所以用獨立環境 .venv-mflux25，不動 uv tool 的 0.19.1：
  .venv-mflux25/bin/python recipes/commercial/ab_next_gen.py --out outputs/ab_next_gen/<名稱> \
      [--models klein-4b,flux3,z-image-turbo] [--cases algiers,...] [--seeds 2]
已存在的圖會跳過（重跑可續跑）；產出原圖、results.json、每題一張對照表 sheet_<題>.jpg。

授權：FLUX 3 是 FLUX Kommunity License（年營收 < 500 萬美元才可商用產出圖，散布前要審圖），
不是 Apache-2.0，所以尚未登錄進 local_models.py 的商用清單。
"""
import argparse
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

GAME = Path.home() / "claude" / "The-Age-of-Exploration"
ART = GAME / "tools/art-pipeline"

MODELS = {
    "klein-4b": dict(label="klein-4B q8 (6 steps)", repo="mflux-community/flux2-klein-4b-mflux-q8", steps=6),
    "flux3": dict(label="FLUX 3 Klein q8 (16 steps)", repo="mflux-community/flux-3-image-klein-mflux-q8", steps=16),
    "z-image-turbo": dict(label="Z-Image Turbo q8 (9 steps)", repo="mflux-community/z-image-turbo-mflux-q8", steps=9),
}


def _module(name):
    spec = importlib.util.spec_from_file_location(name, ART / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cases():
    """回傳 {題名: (提示詞, 寬, 高, [種子...], 出貨圖)}；種子沿用遊戲腳本的算法。"""
    npc = _module("gen_npc_portraits_bug0003")
    pano = _module("gen_port_panoramas_local_klein")
    out = {}
    for short, npc_id in (("algiers", "algiers_info_broker"), ("brunei", "brunei_native_noble")):
        out[short] = (npc.prompt_for(npc_id), 768, 1152, [npc.seed_for(npc_id, k) for k in range(4)],
                      GAME / f"assets/art/characters/npcs/npc_{npc_id}_portrait_512x768.webp")
    era, place, scene = pano.OVERRIDES["quanzhou"][:3]
    out["quanzhou"] = (pano.HEAD.format(era=era, place=place) + scene + pano.BUILDINGS + pano.TAIL, 1376, 768,
                       [1131265990, 424242, 77, 2026],
                       GAME / "assets/art/environments/ports/env_port_quanzhou_base_1920x1080.webp")
    txt = (GAME / "assets/art/ui/_masters/items/gear_merchant_scales_photo.txt").read_text(encoding="utf-8")
    prompt = next(line for line in txt.splitlines() if line.startswith("prompt: "))[len("prompt: "):]
    out["scales"] = (prompt, 1024, 1024, [628426704, 424242, 77, 2026],
                     GAME / "assets/art/ui/items/icon_item_gear_merchant_scales_512.webp")
    return out


def load(key):
    from mflux.models.common.config import ModelConfig
    repo = MODELS[key]["repo"]
    if key == "klein-4b":
        from mflux.models.flux2.variants import Flux2Klein
        return Flux2Klein(model_path=repo, model_config=ModelConfig.flux2_klein_4b())
    if key == "flux3":
        from mflux.models.flux3.variants import Flux3Klein
        return Flux3Klein(model_path=repo, model_config=ModelConfig.flux3_image_klein())
    from mflux.models.z_image import ZImage
    return ZImage(model_path=repo, model_config=ModelConfig.z_image_turbo())


def worker(key, out, names, n_seeds):
    import mlx.core as mx
    t = time.time()
    model = load(key)
    print(f"[{key}] 載入 {time.time() - t:.1f}s", flush=True)
    rows, fail, todo = [], 0, cases()
    for name in names:
        prompt, w, h, seeds, _ = todo[name]
        for k, seed in enumerate(seeds[:n_seeds]):
            path = out / f"{name}__s{k}__{key}.png"
            if path.exists():
                print(f"[{key}] 跳過（已存在）{path.name}", flush=True)
                continue
            mx.reset_peak_memory()
            t = time.time()
            try:
                img = model.generate_image(seed=seed, prompt=prompt, num_inference_steps=MODELS[key]["steps"],
                                           width=w, height=h)
                getattr(img, "image", img).save(path)
            except Exception as e:  # 一張失敗不擋其餘，但 exit code 要反映
                fail += 1
                print(f"[{key}] 失敗 {name} s{k}: {type(e).__name__}: {e}", flush=True)
                continue
            row = dict(model=key, case=name, k=k, seed=seed, size=f"{w}x{h}", seconds=round(time.time() - t, 1),
                       peak_gb=round(mx.get_peak_memory() / 1e9, 2), file=path.name)
            rows.append(row)
            print(f"[{key}] {name} s{k} {row['seconds']}s 峰值 {row['peak_gb']}GB", flush=True)
    (out / f"results_{key}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if fail else 0


def sheet(out, name, case, models, n_seeds):
    """第一欄是遊戲現在的出貨圖，其餘每欄一個模型、每列一顆種子。"""
    from PIL import Image, ImageDraw, ImageFont
    _, w, h, _, shipped = case
    cw = 620 if w <= h else 900
    ch, pad, head = round(cw * h / w), 10, 44
    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 26)
    cols = ["shipped in game"] + [MODELS[m]["label"] for m in models]
    im = Image.new("RGB", (len(cols) * (cw + pad) + pad, n_seeds * (ch + pad) + head + pad), "#181818")
    d = ImageDraw.Draw(im)
    for c, label in enumerate(cols):
        d.text((pad + c * (cw + pad), 8), label, fill="white", font=font)
        for k in range(n_seeds):
            path = (shipped if k == 0 else None) if c == 0 else out / f"{name}__s{k}__{models[c - 1]}.png"
            if path is None:
                continue
            xy = (pad + c * (cw + pad), head + k * (ch + pad))
            if path.exists():
                cell = Image.open(path).convert("RGB")
                cell.thumbnail((cw, ch), Image.LANCZOS)
                im.paste(cell, xy)
            else:
                d.text((xy[0] + 20, xy[1] + 20), "MISSING", fill="red", font=font)
    im.save(out / f"sheet_{name}.jpg", quality=92)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--models", default=",".join(MODELS))
    ap.add_argument("--cases", default="")
    ap.add_argument("--seeds", type=int, default=2, choices=range(1, 5))
    ap.add_argument("--worker", default="", help=argparse.SUPPRESS)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    todo = cases()
    names = [x for x in a.cases.split(",") if x] or list(todo)
    models = [x for x in a.models.split(",") if x]
    bad = [x for x in names if x not in todo] + [x for x in models if x not in MODELS]
    if bad:
        sys.exit(f"不認得：{bad}（題目 {list(todo)}；模型 {list(MODELS)}）")
    if a.worker:
        sys.exit(worker(a.worker, out, names, a.seeds))
    (out / "prompts.json").write_text(json.dumps({n: todo[n][0] for n in names}, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    failed = [m for m in models if subprocess.run(
        [sys.executable, __file__, "--out", a.out, "--cases", ",".join(names), "--seeds", str(a.seeds),
         "--worker", m]).returncode]
    for n in names:
        sheet(out, n, todo[n], models, a.seeds)
    print(f"完成 → {out}；失敗的模型：{failed or '無'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
