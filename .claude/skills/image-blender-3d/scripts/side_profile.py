# 側視逐站量測：把模型側視渲染和參考側視照片，用「機身全長」當尺，逐站量上緣、下緣離鼻尖那一列的距離。
#   python3 side_profile.py <模型側視.png> <參考照> <參考照機鼻 x> <參考照機尾 x> [列範圍 r0 r1] [--len 機長公尺]
#   輸出每站：模型上緣、參考上緣、模型下緣、參考下緣（佔全長 %），以及差距換成公尺（給了 --len 才算）。
#
#   背景判斷（自己改 is_bg_*）：模型渲染是灰色漸層 → 低彩度且夠亮；參考照是藍天 → 藍比紅多 45 以上。
#   參考照下半部若有白霧／地面，用列範圍把它切掉，否則下緣會讀到天空漸層（實際踩過：整欄讀成 9.52%）。
#   ⚠️ 讀數前先看極端值：某站數字突然跳很大，多半是垂尾、主翼投影或背景遮罩錯，不是機身。
#   --model-lum N：模型圖改用「亮度大於 N 就是背景」判斷（仰拍、俯拍時背景漸層偏藍或偏棕，低彩度判斷會失效）。
#
#   🔴 照片若是仰拍或俯拍（看得到主翼下表面／上表面），一定要用同樣的仰角渲染模型再比，不要拿正側面比：
#      從下方 ε 度拍，近側寬度 x 的東西會被往上投影 x·sin ε（YF-23 艙頂 x≈1.2 m、ε≈9° ⇒ 0.2 m），
#      拿正側面的模型去比，會誤以為艙體矮了 0.2 m（v21 因此把後段加高，正前方就變成聳肩）。
#      估仰角：照片裡主翼下表面露出的高度 h 與半翼展 b，sin ε ≈ h / b。
import sys
import numpy as np
from PIL import Image

def is_bg_render(a):
    return (abs(a[..., 0] - a[..., 1]) < 12) & (abs(a[..., 1] - a[..., 2]) < 12) & (a[..., 0] > 110)

def is_bg_sky(a):
    return a[..., 2] > a[..., 0] + 45

def profile(path, is_bg, x0=None, x1=None, rows=None, fracs=None):
    a = np.asarray(Image.open(path).convert('RGB')).astype(int)
    if rows:
        a = a[rows[0]:rows[1]]
    m = ~is_bg(a)
    if x0 is None:
        cols = np.where(m.sum(0) > 2)[0]
        x0, x1 = int(cols.min()), int(cols.max())
    L = x1 - x0
    nose_row = np.where(m[:, x0:x0 + 6].any(1))[0].mean()
    out = {}
    for f in fracs:
        r = np.where(m[:, int(x0 + f * L)])[0]
        if len(r) == 0:
            continue
        out[round(f, 3)] = ((nose_row - r.min()) / L * 100, (r.max() - nose_row) / L * 100)
    return out

if __name__ == '__main__':
    args = sys.argv[1:]
    length = None
    if '--model-lum' in args:
        i = args.index('--model-lum'); lum = float(args[i + 1]); del args[i:i + 2]
        is_bg_render = lambda a: a.mean(-1) > lum
    if '--len' in args:
        i = args.index('--len'); length = float(args[i + 1]); del args[i:i + 2]
    model, ref, rx0, rx1 = args[0], args[1], int(args[2]), int(args[3])
    rows = (int(args[4]), int(args[5])) if len(args) >= 6 else None
    fr = [k / 100 for k in range(5, 96, 3)]
    o = profile(model, is_bg_render, fracs=fr)
    r = profile(ref, is_bg_sky, rx0, rx1, rows, fracs=fr)
    print('站(全長比)  模型上  參考上   模型下  參考下' + ('   上緣差m  下緣差m' if length else ''))
    for f in sorted(o):
        if f not in r:
            continue
        (ot, ob), (rt, rb) = o[f], r[f]
        line = f'{f:5.2f}   {ot:6.2f} {rt:6.2f}   {ob:6.2f} {rb:6.2f}'
        if length:
            line += f'   {(ot - rt) * length / 100:+6.2f}  {(ob - rb) * length / 100:+6.2f}'
        print(line)
