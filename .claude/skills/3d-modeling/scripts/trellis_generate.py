"""一張圖 → 3D 模型（GLB），用微軟 TRELLIS.2（MIT 授權，可商用）的 Hugging Face 官方試用頁面。

用法：
    .venv/bin/python scripts/trellis_generate.py 輸入.png 輸出前綴 [--retry]
產出：輸出前綴.glb（約 10 萬面、貼圖 1024）、輸出前綴_prompt.png（Space 去背後實際吃進去的圖）。

權杖（Hugging Face）：
- 先讀環境變數 HF_TOKEN；沒有就讀 HF_TOKEN_FILE 指向的檔（內容一行 `HF_TOKEN=...`）。
- **絕不印出、不寫進任何檔案或 log**，只在程式內交給 gradio Client。
- 免費帳號的 ZeroGPU 每天只有幾分鐘（約 2～4 個模型）；PRO 每天 25 分鐘。
--retry：額度用完時等（至少 15 分鐘）再試，最多 48 次；單次要等超過 6 小時就放棄（exit 2）。
"""
import os
import re
import shutil
import sys
import time

from gradio_client import Client, handle_file

SPACE = "microsoft/TRELLIS.2"


def _token() -> str | None:
    tok = os.environ.get("HF_TOKEN")
    if tok:
        return tok
    path = os.environ.get("HF_TOKEN_FILE")
    if path and os.path.exists(path):
        for line in open(path):
            if line.strip().startswith("HF_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def generate(img: str, out: str) -> None:
    c = Client(SPACE, verbose=False, token=_token())
    t = time.time()
    c.predict(api_name="/start_session")
    pre = c.predict(handle_file(img), api_name="/preprocess_image")
    shutil.copy(pre, out + "_prompt.png")
    # seed 0、解析度 "1024"；匯出時 Space 規定最少 10 萬面（之後用 decimate.sh 減面）
    c.predict(handle_file(pre), 0, "1024", api_name="/image_to_3d")
    glb, _ = c.predict(100000, 1024, api_name="/extract_glb")
    shutil.copy(glb, out + ".glb")
    print(f"GLB {out}.glb（{time.time() - t:.0f} 秒）", flush=True)


def main() -> None:
    img, out = sys.argv[1], sys.argv[2]
    retry = "--retry" in sys.argv
    for attempt in range(48 if retry else 1):
        try:
            generate(img, out)
            return
        except Exception as e:  # gradio 的 AppError 等
            msg = str(e)
            m = re.search(r"Try again in (\d+):(\d+):(\d+)", msg)
            quota = "quota" in msg.lower()
            print(f"{time.strftime('%H:%M')} 失敗（第 {attempt} 次）：{msg[:160]}", flush=True)
            if not (retry and quota):
                sys.exit(1)
            wait = max(int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + 30, 900) if m else 900
            if wait > 6 * 3600:
                print("額度要等超過 6 小時，放棄", flush=True)
                sys.exit(2)
            time.sleep(wait)
    sys.exit(1)


if __name__ == "__main__":
    main()
