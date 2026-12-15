# 對照總表：每列「左＝模型、右＝參考照」，各縮到 800×500 置中、左上角標字。給美編或自己並排比對用。
#   python3 pair_sheet.py <out.jpg> <模型圖> <左標籤> <參考圖[@x0,y0,x1,y1][@mirror]> <右標籤> [下一列四個參數 ...]
#   參考圖後面可接 @裁切框（原圖像素座標）與 @mirror（左右翻轉，讓機首方向和模型一致）。
#   ⚠️ 裁切框一律用原圖座標：先印 Image.open(p).size。看圖工具顯示的是縮小後的座標（實際踩過：w24 原圖大 1.82 倍，裁到天空）。
#   ⚠️ 美編腳本一次最多兩張圖，一張總表放 3～4 列就好，太高會被縮到看不清。
import sys
from PIL import Image, ImageDraw, ImageOps

def load(spec):
    parts = spec.split('@')
    im = Image.open(parts[0]).convert('RGB')
    for p in parts[1:]:
        if p == 'mirror':
            im = ImageOps.mirror(im)
        else:
            im = im.crop(tuple(int(v) for v in p.split(',')))
    return im

def fit(im, w=800, h=500, bg=(40, 40, 40)):
    im = im.copy(); im.thumbnail((w, h))
    c = Image.new('RGB', (w, h), bg); c.paste(im, ((w - im.width) // 2, (h - im.height) // 2))
    return c

if __name__ == '__main__':
    out, rest = sys.argv[1], sys.argv[2:]
    rows = [rest[i:i + 4] for i in range(0, len(rest), 4)]
    S = Image.new('RGB', (1600, 500 * len(rows)), (40, 40, 40)); d = ImageDraw.Draw(S)
    for k, (a, la, b, lb) in enumerate(rows):
        S.paste(fit(load(a)), (0, 500 * k)); S.paste(fit(load(b)), (800, 500 * k))
        d.text((8, 500 * k + 6), la, fill='red'); d.text((808, 500 * k + 6), lb, fill='red')
    S.save(out, quality=88)
    print(out, S.size)
