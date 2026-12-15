#!/bin/zsh
# TRELLIS 產出的 GLB → 遊戲可用的版本＋檢查圖。
#   process.sh 原始.glb 輸出資料夾 [--ship] [--yaw=180] [--recolor-opts="--nocross --k=0.62"]
# 產出（輸出資料夾）：
#   <名>_lod.glb        減面後（約 1.7 萬面）
#   <名>_clean.glb      再刪掉和主體脫開、位在頂端的小碎片（桅頂小旗等）
#   <名>_albedo.png     原始底色貼圖
#   <名>_tint.png       --ship 時：帆壓成暖帆布色、船殼壓暗後的底色貼圖（遊戲裡換上這張）
#   <名>_views.png      8 航向檢查圖（找 yaw、看瑕疵）
# ⚠️ 原始材質帶金屬度貼圖，順光下像鋁箔 —— 進遊戲時把金屬度設 0、粗糙度約 0.85（見 SKILL.md）。
set -e
HERE=${0:A:h}
PY=$HERE/../.venv/bin/python
src=$1; out=$2; shift 2
ship=0; yaw=180; ropts=""
for a in "$@"; do
  case $a in
    --ship) ship=1 ;;
    --yaw=*) yaw=${a#--yaw=} ;;
    --recolor-opts=*) ropts=${a#--recolor-opts=} ;;
  esac
done
mkdir -p $out
name=${${src:t}%.glb}
$HERE/decimate.sh $src $out/${name}_lod.glb >/dev/null
$PY $HERE/drop_floaters.py $out/${name}_lod.glb $out/${name}_clean.glb
$PY $HERE/extract_albedo.py $out/${name}_clean.glb $out/${name}_albedo.png
tex=$out/${name}_albedo.png
if [ $ship = 1 ]; then
  $PY $HERE/recolor_ship.py $out/${name}_clean.glb $out/${name}_albedo.png $out/${name}_tint.png ${=ropts}
  tex=$out/${name}_tint.png
fi
$PY $HERE/render_views.py $out/${name}_clean.glb $out/${name}_views.png --yaw=$yaw --albedo=$tex
echo "完成：$out/${name}_clean.glb（檢查圖 ${name}_views.png，yaw=$yaw）"
