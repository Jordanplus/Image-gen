# ☁️ 線上生圖路線（apipass.dev：GPT Image 2.6 / Nano Banana 3）

本資料夾是 Image-gen 的**線上備援路線**，補在本機 ComfyUI 堆疊（SDXL / FLUX，見專案根 `docs/METHODS.md`）旁邊。
當你要的是**圖內文字 / 地圖 / 文件感 UI** 或臨時想用雲端模型對照時，走這條最快——
所有後端都經 **apipass.dev** 聚合閘道，**單一金鑰** `APIPASS_API_KEY`。

| 路線 | 在哪 | 何時用 |
| :--- | :--- | :--- |
| 本機 ComfyUI（SDXL/FLUX，鎖臉、4K Tiled） | 專案根 `scripts/`、`recipes/` | 寫實人像、量產、零成本、隱私 |
| **線上 apipass（本資料夾）** | `cloud/` | 圖內文字 / 文件 UI / 雲端模型快速對照、無本機 GPU 時 |

---

## 🔑 金鑰

集中於 `/Users/mcgradymac/claude_prjs/apipass.env` 的 `APIPASS_API_KEY=apk_...`，
`generate_image.py` import 時**自動載入**（先讀 cwd `.env`，再讀此檔）。
也可臨時 `export APIPASS_API_KEY=apk_...`。MacBook Pro M5 的金鑰位置不同，見 [`APIPASS-MODELS.md`](APIPASS-MODELS.md) 最後一節。

> ⚠️ 金鑰只注入 env，**絕不** cat / Read / echo 其值。apipass key 只送往 `api.apipass.dev`。
> auto 模式會擋「送 key 給外部服務」——首次執行請用 `! python cloud/...` 或加 Bash 允許規則。

---

## 🚀 快速開始（從專案根或 `cloud/` 執行）

```bash
# 預設後端 = openai（gpt-image-2.6 Sunburst，線上首選；-m fast 改用 Flare）
python cloud/generate_image.py -p "a 16th-century world map cartouche with ornate latin labels" \
       -o out.png -q 2K -a 16:9

# 用 Nano Banana 3（可到 8K）
python cloud/generate_image.py -b gemini -p "..." -o out.jpg -q 8K

# Identity Lock：拿一張參考圖鎖角色，轉風格 / 換場景（image-to-image）
python cloud/generate_image.py -b openai -p "the same person, photorealistic portrait" \
       -o out.png -r ref.png

# 任意 apipass 模型（flux / qwen / seedream …）
python cloud/generate_image.py -b apipass --apipass-model flux/flux-pro-image-2 -p "..." -o out.png
```

> 📋 **可選模型清單**（19 個圖像模型、單價、API ID 規則、依用途挑、各模型參考圖欄位差異）：[`APIPASS-MODELS.md`](APIPASS-MODELS.md)

### 🆕 新功能（2026-12-23，用 `--opt 欄位=值` 開啟，可重複）

```bash
# 透明背景（去背素材；1K–4K，輸出要用 .png）
python cloud/generate_image.py -b gemini -p "a brass compass, isolated object" -o icon.png --opt background=transparent

# 上網查證後再畫（地標、近期事物）
python cloud/generate_image.py -b gemini -p "..." -o out.png --opt enable_web_search=true

# 只改遮罩白色的部分：遮罩是和第一張參考圖同尺寸的黑白 PNG，要放在公開網址
python cloud/generate_image.py -b gemini -p "replace the sign with a red lantern" -r base.png -o out.png \
       --opt mask_url=https://example.com/mask.png

# GIF 動畫（2–64 格；每格 20–2000 毫秒）與 SVG 向量圖；兩者都不能搭配參考圖
python cloud/generate_image.py -p "a flag waving, simple flat style" -o flag.gif \
       --opt output_format=gif --opt frame_count=12 --opt frame_duration_ms=80
python cloud/generate_image.py -p "a minimal anchor logo" -o logo.svg --opt output_format=svg
```

| 功能 | 模型 | 每張點數 |
|---|---|---|
| 8K（只輸出 JPEG；Google 未說明是直接生成還是放大） | Nano Banana 3 | 11.55 |
| 透明背景、遮罩改圖、網路搜尋 | Nano Banana 3 | 7.39／11.09／24.86／74.85（1K／2K／4K／8K，一律走官方通道，比一般貴） |
| GIF、SVG | GPT Image 2.6 | 18.5 |
| 參考圖增加 | GPT Image 2.6 最多 16 張、Nano Banana 3 最多 14 張 | 不加價 |

`--opt` 會把欄位原樣送出，寫錯欄位名稱不會先檢查。Nano Banana 3 還有拆圖層、摳物件、放大三個獨立工具，**這個 repo 還沒接**。

A/B 對照（同 prompt 兩後端並排）：

```bash
python cloud/ab_compare.py -p "<你的 prompt>" -q 2K -a 16:9 -o cloud/ab_out
# 預設 A=gemini B=openai，皆經 apipass；缺 key 的那邊自動略過
```

底層 adapter 也可單獨用：

```bash
python cloud/apipass_gen.py --prompt-file p.txt -o out.png --aspect 16:9 -q 2K -r ref.png
```

---

## 🎛️ `generate_image.py` 旗標

| 旗標 | 說明 |
| :--- | :--- |
| `-b {openai,gemini,apipass,gemini-direct,openai-direct}` | 後端（前三者經 apipass.dev）：`openai`=gpt-image-2.6（**預設/首選**）/ `gemini`=nano-banana-3 / `apipass`=自訂 model；`*-direct`=直連官方 SDK |
| `--apipass-model <id>` | `-b apipass` 時指定，如 `openai/gpt-image-2.6-flare`、`openai/gpt-image-2`（舊版，OpenAI 公告 2027-02-10 停用）、`google/nano-banana-pro`、`flux/flux-pro-image-2`、`qwen/qwen-image-2`、`seedream/seedream-5-lite-image` |
| `-m {standard,ultra,fast}` | 等級；openai→`fast`=gpt-image-2.6-flare / 其餘=sunburst，並對應 quality low/medium/high；gemini 第 3 代沒有分等級，不影響 |
| `-q {1K,2K,4K,8K}` | 解析度（8K 只有 nano-banana-3，其他模型送出前就會擋下；apipass `input.resolution`；openai-direct 換算成精確尺寸，如 4K 16:9=3840x2160）；省略＝模型預設 |
| `-a {1:1,16:9,9:16,4:3,3:4}` | 長寬比；省略＝模型預設 1:1 |
| `-r <img...>` | Identity Lock 參考圖（張數上限與欄位名稱依模型自動處理，超過會提示略過幾張） |
| `-u {x2,x4}` | LANCZOS 後處理放大（純拉伸不增細節；真高解析用 `-q`） |
| `-s <int>` | Seed（僅 `gemini-direct` 生效；apipass / openai 忽略） |
| `--openai-quality {low,medium,high,xhigh,max,auto}` | 僅 `openai-direct`：指定 gpt-image-2.6 quality（xhigh/max 較貴）；省略＝依 `-m` 對應。**未實測** |
| `--opt 欄位=值` | apipass 模型的其他功能，可重複；見上面「新功能」 |

---

## 📦 依賴

apipass 路線只需 **標準庫 + Pillow + python-dotenv**（系統 python3 已具備，無需 venv）。
`gemini-direct` 另需 `google-genai`、`openai-direct` 另需 `openai`（見 `requirements.txt`）。

---

## ⚙️ 運作原理（apipass adapter）

非同步任務制：`POST /api/v1/jobs/createTask` → 輪詢 `/api/v1/jobs/recordInfo` → 下載 CDN 圖（常為 JPEG，
`_save_image` 依副檔名正規化）。參考圖本地檔自動轉 `data:image/...;base64`（Identity Lock / image-to-image）。

> 🪤 **陷阱（已處理）**：`recordInfo` 會在 `param` 等欄位**原樣回吐輸入**（含參考圖 base64）。
> 結果抽取時 `_walk(skip=_ECHO_KEYS)` 會跳過這些子樹，否則會把**輸入參考圖誤當輸出**（「回傳同一張圖」）。

> 🧩 **各模型的欄位不同**（`apipass_gen.py` 的 `MODEL_FIELDS` 自動處理；出處：各模型頁，2026-12-23 查）：
>
> | 模型 | 參考圖 | 比例 | 解析度 | `quality` |
> |---|---|---|---|---|
> | `openai/gpt-image-2.6-*` | `input_urls`（16） | `aspect_ratio` | 1k/2k/4k | ✅ |
> | `openai/gpt-image-2.5-*` | `input_urls`（16） | `aspect_ratio` | 1k/2k/4k | 不送 |
> | `google/nano-banana-3` | `image_urls`（14） | `size` | 1K/2K/4K/8K | 無 |
> | `google/nano-banana-pro` | `image_input`（8） | `aspect_ratio` | 1K/2K/4K | 無 |
> | `google/nano-banana-2`／`-2-1` | `image_input`（14） | `aspect_ratio` | 1K/2K/4K | 無 |
> | 其他 | `images`（5） | `aspect_ratio` | 1k/2k/4k | ✅ |
>
> 2026-12-23 以前 Nano Banana 系列的參考圖都送成 `images`，**當時的參考圖很可能沒有生效**。
>
> **已實測**（2026-12-23，GPT Image 2.6 Sunburst 文字生圖）：`-q 1K` 得到 1254×1254、約 18 秒；`-q 4K` 得到 4096×4096、約 48 秒，
> 但放大到 100% 看，紙紋、刻度、繩索偏糊，細節不到 4K 水準。
> Nano Banana 3 `-q 8K` 得到 8192×8192 JPEG（15.6 MB）、約 5 分鐘，放大後刻度、金屬刮痕、文字都清楚，細節明顯較好。以上各只測一張。
>
> **出錯時**：`401 Invalid API key` 是舊金鑰已被 apipass 停用，到 apipass 後台重建；`403 error code: 1010` 是 Cloudflare 擋掉用戶端名稱，更新 `apipass_gen.py` 即可。
>
> ⚠️ **尚未實測**（只用本機假伺服器驗證欄位）：`--opt` 各功能，
> 以及本機參考圖能不能用：`-r 本機檔案` 會轉成 base64 送出，但 Nano Banana Pro 的模型頁寫明「要給上傳後的網址，不是檔案內容」，
> 其他模型頁也都要求公開網址。**參考圖沒作用或被拒時，改用 `-r https://公開網址`**。
