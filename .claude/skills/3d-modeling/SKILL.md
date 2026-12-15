---
name: 3d-modeling
description: 從一張圖生成可商用的 3D 模型（GLB），用微軟 TRELLIS.2（MIT）的 Hugging Face Space，接著減面、修材質、調色、刪浮空碎片、校正方向並出 8 方向檢查圖。凡是要「做 3D 模型」「把這張圖變成 3D」「生成 GLB／glTF」「遊戲用的 3D 船／道具／建築」「圖生 3D」「image to 3D」，或要把現有立繪、去背圖、生圖結果變成可在 Godot 裡轉動的模型時，都用這個 skill —— 即使使用者沒說 TRELLIS 或 GLB。
---

# 圖 → 3D 模型（TRELLIS.2）

產出：一個約 1.7 萬面、帶 1024 貼圖的 GLB，加一張 8 方向檢查圖。授權全程可商用（klein-4b Apache-2.0、TRELLIS.2 MIT）。
這套流程是在 The-Age-of-Exploration 做 10 艘帆船時磨出來的；各步驟為什麼這樣做、試過哪些沒用，寫在
`references/lessons.md` —— **第一次用、或結果怪怪的時候先讀它**。

所有指令從本 skill 的資料夾執行（`cd .claude/skills/3d-modeling`）；`.venv/` 已裝好 gradio_client、numpy、pillow、scipy。
沒有的話：`uv venv .venv --python 3.12 && uv pip install --python .venv/bin/python gradio_client numpy pillow scipy`。
減面要 `npx`（Node）。

## 流程

### 1. 準備輸入圖（乾淨、綠幕、四分之三視角）

已經有一張去背好、物體完整入鏡的圖就跳到第 2 步。否則用本地 klein-4b 生：

```bash
~/.local/share/uv/tools/mflux/bin/python scripts/gen_input.py \
  --desc "a Mediterranean xebec: long low dark weathered brown wooden hull, three masts with large lateen sails of weathered cream canvas, empty deck" \
  --ref 參考立繪.png --seeds 11 23 --out 工作資料夾 --name xebec
.venv/bin/python scripts/cut_green.py 工作資料夾/xebec_23.png 工作資料夾/xebec_in.png
```

- 每個種子都看一眼再挑。挑「沒有人、旗、紋章、破洞」的那張 —— 輸入圖上的小東西到 3D 裡都會變成瑕疵。
- 想要的顏色（深色船殼等）直接寫在描述裡；不要的東西就別提它（這個模型不吃負面提示詞）。
- **帆船**：AI 的帆最後會被換掉（見第 4b 步），輸入圖只要**船身**好看——深色船殼、船樓清楚、甲板乾淨。
  不要花時間生「帆斜開」的圖：TRELLIS 一律把帆擺回和中線平行。

### 2. 生成 GLB（雲端，要 Hugging Face 權杖）

```bash
HF_TOKEN_FILE=<本機放權杖的 .env 檔> .venv/bin/python scripts/trellis_generate.py 工作資料夾/xebec_in.png 工作資料夾/xebec --retry
```

- 權杖：環境變數 `HF_TOKEN`，或 `HF_TOKEN_FILE` 指向一個含 `HF_TOKEN=...` 的檔。**不要 cat／印出那個檔、不要把權杖寫進任何檔案或指令輸出。**
  問使用者權杖檔在哪；這台機器上慣例放在 `~/claude_prjs/` 底下的 `.env` 檔。
- 一個模型約 1～2 分鐘。免費額度一天只夠幾個；`--retry` 會在額度用完時每 15 分鐘重試（最多 12 小時）。
  多個要排隊時，用迴圈依序跑（不要同時開好幾個，額度是同一份）。

### 3. 後處理＋檢查圖

```bash
scripts/process.sh 工作資料夾/xebec.glb 工作資料夾/out --yaw=180          # 一般物體
scripts/process.sh 工作資料夾/xebec.glb 工作資料夾/out --ship --yaw=180   # 帆船：帆調成暖帆布色、船殼壓暗
```

產出 `<名>_clean.glb`（減面＋刪浮空碎片）、`<名>_tint.png`（帆船調色後的底色貼圖）、`<名>_views.png`（8 方向檢查圖）。
帆船調色的選項（`--recolor-opts=`）：`--nocross` 抹掉碎掉的紋章、`--k=0.62` 指定船殼壓暗倍數（本來就深的船用 `--k=1`）、
`--brown=0.68` 更偏褐（蓋掉粉紅色調）。

### 4. 找方向（yaw）

打開 `<名>_views.png`。慣例：鏡頭在南方上空往北看，**h=0 要看到船尾（往北開）、h=90 船頭朝右（往東開）**。
不對就換 `--yaw=` 重畫（只重畫檢查圖：`.venv/bin/python scripts/render_views.py 模型.glb 檢查.png --yaw=90 --albedo=貼圖.png`）。
常見值 180、90、270；**每個模型都要看**，TRELLIS 的前方軸不固定。找到的 yaw 就是 Godot 裡 `rotation.y = -deg_to_rad(航向 + yaw)` 的 yaw。

**船一定要再用俯視圖確認**：左右近乎對稱的小船在 8 方向圖上會判反（實例：漁船判錯，一直倒著開）。
```bash
.venv/bin/python scripts/side_grid.py 模型.glb 側視.png --yaw=90 --albedo=貼圖.png
```
下半張是甲板以下的俯視：**右端要是尖頭（船頭）**、左端是寬平的船尾；不是就把 yaw 加 180。上半張帶刻度的側視圖接著第 4b 步要用。

### 4b. 帆船：只留船身、帆裝用程式做

AI 的帆一律和船的中線平行，平的帆必然有某個航向側對鏡頭、變成一根細條；放大、傾斜都救不了（美編審過四輪的結論）。
遊戲用的帆船改成「AI 船身＋程式帆裝」：

```bash
# 1) 在 side_grid 的側視圖上量甲板／船樓頂的高度剖面 u:v（u 船尾 0 → 船頭 1）
.venv/bin/python scripts/strip_above_deck.py 模型.glb 船身.glb --yaw=90 --cut="0:.30,.2:.24,1:.24" \
    --albedo=貼圖.png [--outboard] [--stern-trim=0.12]       # --outboard 刪槳與錨（小尺寸下像蜘蛛腳）
# 2) 轉到固定座標（船頭 −Z、船底中心原點）；--height 給「原模型含帆」的高，帆裝才共用同一單位
.venv/bin/python scripts/canonicalize.py 船身.glb 船身_canon.glb --yaw=90 --height=<原模型高>
```

帆裝（桅杆、帆桁、支索、鼓起的帆面）不在本 skill 複製一份——**參考實作在 The-Age-of-Exploration**：
`tools/art-pipeline/ship3d/build_ship3d.py`（手量資料、帆的種類與擺角）、`src/ui/sailing/ship_model_3d.gd`（Godot 讀取）、
`assets/shaders/sailing/sailing_sail.gdshader`（帆布的縫線、竹條、紋章、污漬都在 shader 算）。要點：
橫帆繞桅轉約 22 度、三角帆往下風擺約 28 度、**多桅縱帆每桅錯開擺角**（例 50／40／30）、中式硬帆扇形散開；
同一艘的帆、圓柱、支索各合併成一個網格（省 draw call）。

### 5. 進遊戲（Godot）

- 載入：正式資產放進專案讓 Godot 匯入（`.glb` 變 PackedScene），原型可以用 `GLTFDocument.append_from_file()` → `generate_scene()`；底部中心對準原點。
- **貼圖匯入設定**：照片型貼圖用 Lossy、品質 0.9（Lossless 會讓 build 膨脹約 4.5 倍；The-Age-of-Exploration 有測試會擋）；
  3D 模型的貼圖要開 mipmap（遠看才不閃）。
- **材質一定要覆寫**：金屬度 0、去掉金屬度／粗糙度貼圖、粗糙度約 0.85（原始材質在順光下像鋁箔）；帆船把底色貼圖換成 `_tint.png`。
- The-Age-of-Exploration 的截圖工具已有這些參數：`tools/qa/sailing_3d_capture.gd --ship_model= --ship_model_yaw= --ship_model_albedo= --ship_model_height= --turntable= --turntable_step=`。

### 6. 給美編審，再給使用者看

遊戲資產的成品先交美編（art-reviewer）審：給它檢查圖、遊戲內截圖（含**最壞角度**，不能只給好看的 45 度）。
回報時附上它的判定與它挑出、還沒改的問題。

## 已知限制（先講給使用者聽，免得白做）

- **帆船的帆一定和船中線平行**（輸入圖畫成帆斜開也會被擺正），某些航向會變一根細條；放大、傾斜都救不了。
  遊戲用的帆船：**只取 AI 的船身，帆裝用程式做**（鼓帆＋多桅錯開擺角），詳見 `references/lessons.md`〈帆船特有的問題〉。
- 船頭方向：8 方向檢查圖對左右近乎對稱的小船會判反，一律再用 `side_grid.py` 的俯視圖確認。
- 細繩、旗桿這類細東西在減面後會斷，變成浮空碎片（第 3 步會刪掉頂端那些，其他要看檢查圖）。
- 貼圖上的文字、紋章會碎；要保留就另外貼乾淨的貼圖。
