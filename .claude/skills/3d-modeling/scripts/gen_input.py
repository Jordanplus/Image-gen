"""用本地 FLUX.2-klein-4B（Apache-2.0，可商用）生 TRELLIS 的輸入圖：綠幕、整個物體入鏡、四分之三視角。

要用有 mflux 的 Python 跑（站內 venv 沒有 mflux）：
    ~/.local/share/uv/tools/mflux/bin/python scripts/gen_input.py --desc "物體描述（英文）" --out 輸出資料夾 \
        [--ref 參考圖.png] [--seeds 11 23] [--view "視角描述"] [--name 檔名前綴]
每個種子一張 1024² 的 <name>_<seed>.png（約 30～70 秒一張）。挑好的那張再用 cut_green.py 去背。

提示詞的經驗（見 references/lessons.md）：
- 四分之三視角比正側面好：TRELLIS 從一張圖猜深度，斜一點的圖給的立體線索多；
- 只寫想要的東西（蒸餾模型不吃負面提示詞）：寫「Empty deck」比寫「no crew」有效；不要的東西就別提它的名字；
- 參考圖上有的紋章、旗子、人，模型常照抄 —— 生完要看。
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "recipes"))   # Image-gen/recipes
import local_models as lm  # noqa: E402

BG = ("The whole object is shown complete, centered, isolated on a perfectly flat solid pure green chroma-key background "
      "(#00FF00), no ground, no water, no sky, no horizon. Photorealistic, sharp detail, soft even daylight.")
VIEW = "seen from a three-quarter angle, slightly from above"

ap = argparse.ArgumentParser()
ap.add_argument("--desc", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--ref")
ap.add_argument("--seeds", type=int, nargs="+", default=[11, 23])
ap.add_argument("--view", default=VIEW)
ap.add_argument("--name", default="input")
a = ap.parse_args()
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)
model = lm.load("klein-4b", "commercial", edit=bool(a.ref))   # 授權把關：商用只准 Apache-2.0
lead = "Photo of the same object as in the reference image, " if a.ref else "Photo of "
for s in a.seeds:
    p = out / f"{a.name}_{s}.png"
    if p.exists():
        continue
    kw = {"image_paths": [a.ref]} if a.ref else {}
    img = lm.generate(model, "klein-4b", prompt=f"{lead}{a.desc}, {a.view}. {BG}", seed=s, width=1024, height=1024, **kw)
    lm.save(img, p)
    print(p, flush=True)
