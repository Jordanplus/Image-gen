#!/usr/bin/env python3
"""產生 GUI 固定使用的虛構人物參考圖（正面、微笑），寫到 refs/gui_character/。

.venv-mflux25/bin/python recipes/gui/make_character.py [--seed 7]
已經有圖時不覆蓋，要換人請先移走舊圖。先用文字生正面照，再以正面照當參考生微笑照，才會是同一個人。
沒有做側面照：2026-12-23 試過三種寫法，FLUX 3 以同背景的正面照當參考時都不轉頭。
存檔前裁到只剩臉和頭髮：留著衣服的話，參考圖裡的 T 恤會被帶進成品。
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "recipes"))
os.chdir(ROOT)
import local_models as lm  # noqa: E402
import presets  # noqa: E402
from PIL import Image  # noqa: E402

OUT = Path("refs/gui_character")
COMMON = ("She wears a plain grey crew-neck T-shirt. Plain light grey studio backdrop, soft even daylight, "
          "realistic photo, natural skin texture, sharp focus.")
CROP = (114, 0, 654, 540)  # 768×768 裡的臉與頭髮


def main():
    ap = argparse.ArgumentParser(description="產生 GUI 的虛構人物參考圖")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    if OUT.is_dir() and any(OUT.iterdir()):
        raise SystemExit(f"✗ {OUT} 已經有檔案，不覆蓋；要換人請先移走")
    size = dict(seed=a.seed, width=768, height=768)
    OUT.mkdir(parents=True, exist_ok=True)
    full = Path("outputs/gui_character")  # 未裁切的原圖
    model = lm.load("flux3-klein", "personal")
    front = lm.save(lm.generate(model, "flux3-klein", prompt=(
        f"Head-and-shoulders portrait photograph of {presets.CHARACTER}, facing the camera directly with a neutral "
        f"expression. {COMMON}"), **size), full / "1_front.png")
    model = None
    lm.free()
    model = lm.load("flux3-klein", "personal", edit=True)
    smile = lm.save(lm.generate(model, "flux3-klein", image_paths=[front], prompt=(
        f"Head-and-shoulders portrait photograph of the same woman shown in image 1, facing the camera with a wide "
        f"natural smile. {COMMON} Her face, facial features, age and hairstyle are identical to image 1."), **size),
        full / "2_smile.png")
    for path in (front, smile):
        Image.open(path).crop(CROP).save(OUT / path.name)
        print(f"✓ {OUT / path.name}", flush=True)


if __name__ == "__main__":
    main()
