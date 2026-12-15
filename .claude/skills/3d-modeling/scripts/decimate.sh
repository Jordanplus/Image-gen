#!/bin/zsh
# 減面：decimate.sh in.glb out.glb [比例=0.1]
# TRELLIS.2 匯出最少 10 萬面；遊戲用約 1～2 萬面。
# -si：保留貼圖接縫的簡化（0.1 ⇒ 約 1.7 萬面）。不要用 -sa（強制到目標面數）：會把貼圖座標弄壞，貼圖整片錯位。
# -noq：不量化頂點（後面的 Python 工具讀的是 float）。
npx -y gltfpack -i "$1" -o "$2" -si "${3:-0.1}" -noq
