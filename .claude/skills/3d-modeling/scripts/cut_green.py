"""綠幕去背：python3 cut_green.py in.png out.png

本地 klein-4b 生的輸入圖請用純綠背景（提示詞寫 `isolated on a perfectly flat solid pure green chroma-key background (#00FF00)`）。
- 透明度看「綠比紅藍中較大者多出的比例」，地上的暗綠陰影比例一樣高，會跟背景一起去掉；
- 只留和主體連在一起的最大一塊；
- 去綠反光：綠不得高於紅藍平均（帆布、木頭被綠幕照成黃綠）；
- 裁到主體外框。
TRELLIS 自己也會去背，但綠幕先去乾淨，模型邊緣不會帶綠邊。
"""
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

a = np.asarray(Image.open(sys.argv[1]).convert("RGB")).astype(np.float32)
r, g, b = a[..., 0], a[..., 1], a[..., 2]
ratio = (g - np.maximum(r, b)) / (g + 1.0)
alpha = 1.0 - np.clip((ratio - 0.45) / (0.62 - 0.45), 0.0, 1.0)
lab, n = ndimage.label(alpha > 0.5)
if n > 1:
    sizes = ndimage.sum(np.ones_like(alpha), lab, range(1, n + 1))
    alpha = alpha * ndimage.binary_dilation(lab == 1 + int(np.argmax(sizes)), iterations=3)
g2 = np.minimum(g, (r + b) * 0.5 + 4.0)
im = Image.fromarray(np.dstack([r, g2, b, alpha * 255.0]).clip(0, 255).astype(np.uint8), "RGBA")
im.crop(im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()).save(sys.argv[2])
print(sys.argv[2])
