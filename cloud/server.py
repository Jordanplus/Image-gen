#!/usr/bin/env python3
"""image-gen 個人手機後端 (MVP)。

    [Android PWA] --Tailscale/LAN--> [Mac Mini: FastAPI /generate]
      ├─ claude -p (訂閱) 看參考圖 + 寫 prompt(依選到的生圖模型調風格)  ← 免費(吃訂閱)，不可設 ANTHROPIC_API_KEY
      └─ apipass_gen.generate_apipass(...) → apipass gpt-image-2.5 / nano-banana → 回圖

跑（從 cloud/ 目錄）：
    pip install fastapi "uvicorn[standard]" python-multipart   # + 既有 pillow / python-dotenv
    uvicorn server:app --host 0.0.0.0 --port 8765
手機（同 Tailscale/LAN）開 http://<mac-mini>:8765 → 「加到主畫面」。
APIPASS_API_KEY 由 apipass_gen 自動從 apipass.env 載入；金鑰只在這台機器、永不進手機。
部署成 24/7 服務 + Tailscale 見 cloud/PHONE-APP.md。
"""
import base64
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from apipass_gen import generate_apipass

HERE = Path(__file__).resolve().parent
OUT_DIR = Path(tempfile.gettempdir()) / "imagegen_out"
OUT_DIR.mkdir(exist_ok=True)

# ── 本地模型（FLUX.2 klein-4B，跑在這台 24GB Mac Mini）────────────────────────
# 由 klein_worker.py 承載：隨需啟動、閒置 10 分自動結束釋放 RAM（見該檔說明）。
# worker 用 mflux 的 venv 跑（與 server 的 .venv 隔離），server 只透過本機 HTTP 溝通。
MFLUX_PY = os.path.expanduser("~/.local/share/uv/tools/mflux/bin/python")
KLEIN_WORKER = str(HERE / "klein_worker.py")
KLEIN_PORT = int(os.environ.get("KLEIN_PORT", "8772"))
KLEIN_URL = f"http://127.0.0.1:{KLEIN_PORT}"
KLEIN_IDLE = os.environ.get("KLEIN_IDLE", "600")  # 閒置幾秒後 worker 自我結束
LOCAL_MODELS = {"local/flux2-klein-9b", "local/flux2-klein-9b-uncensored"}  # 手機下拉用這個 value 走本地

# ── 圖像模型 → 寫 prompt 時要對齊的目標 ────────────────────────────────────────
# 不同家族吃的 prompt 風格不同，寫 prompt 的 system 指令要跟著手機上選到的模型走，
# 否則選 nano-banana 卻拿到照 gpt-image 調的句子。(name, 風格提示)
DEFAULT_IMAGE_MODEL = "openai/gpt-image-2.5-sunburst"
# gpt-image-2.5 寫法取自 OpenAI Image prompting guide（2026-09）：場景→主體→細節→限制；圖內文字加引號；
# 參考圖依序稱 image 1/2…並說明角色與要保留的部分。官方表示 Flare / Sunburst 用同一套寫法。
_GPT25_STYLE = (
    "Order the prompt as scene, subject, details, then constraints, and put any text that must "
    "appear in the image in quotes with its placement. When reference images are provided, call "
    "them image 1, image 2… in the order listed, state each one's role (subject, style, clothing or "
    "background) and name what must stay unchanged, such as face, identity and pose.")
PROMPT_TARGETS = {
    "openai/gpt-image-2.5-sunburst": ("gpt-image-2.5 Sunburst", _GPT25_STYLE),
    "openai/gpt-image-2.5-flare": ("gpt-image-2.5 Flare", _GPT25_STYLE),
    "openai/gpt-image-2": (
        "gpt-image-2",
        "It follows long literal instructions well, so be explicit about layout, "
        "materials and any text that must appear in the image."),
    "google/nano-banana-pro": (
        "Nano Banana Pro (gemini-3-pro-image)",
        "It reads prompts as natural language, so write flowing sentences describing "
        "scene, lighting and camera instead of a keyword list."),
    "google/nano-banana-2": (
        "Nano Banana 2 (gemini-3.1-flash-image)",
        "It reads prompts as natural language and is the fast tier, so keep to one "
        "clearly described scene in plain sentences rather than a keyword list."),
    "local/flux2-klein-9b": (
        "FLUX.2 klein-9B",
        "It is a high-fidelity distilled model with reference image editing capability. "
        "When reference images are provided, call them image 1, image 2... and explicitly state: "
        "'Keep the person\'s face, identity, facial features, skin tone, and hairstyle identical to the reference photo.' "
        "Describe the scene and lighting with concrete visual details."),
    "local/flux2-klein-9b-uncensored": (
        "FLUX.2 klein-9B Uncensored",
        "It is an uncensored high-fidelity distilled model with reference image editing capability. "
        "When reference images are provided, call them image 1, image 2... and explicitly state: "
        "'Keep the person\'s face, identity, facial features, skin tone, and hairstyle identical to the reference photo.' "
        "Describe the scene, attire, and lighting with direct, vivid visual details."),
}
# prompt 字數上限：2.5/9B 要寫參考圖角色與保留項，80 字太緊；其餘維持 80。
PROMPT_MAX_WORDS = {
    "openai/gpt-image-2.5-sunburst": 120,
    "openai/gpt-image-2.5-flare": 120,
    "local/flux2-klein-9b": 120,
    "local/flux2-klein-9b-uncensored": 120,
}

_worker_proc = None
_worker_lock = threading.Lock()


def _klein_health():
    """worker 活著就回它的狀態 dict，否則 None。"""
    try:
        with urllib.request.urlopen(f"{KLEIN_URL}/health", timeout=2) as r:
            return json.loads(r.read())
    except Exception:  # noqa: BLE001
        return None


def ensure_klein_worker():
    """確保本地 worker 在跑；沒在跑就用 mflux venv 把它拉起並等到 ready。"""
    global _worker_proc
    if _klein_health():
        return
    with _worker_lock:
        if _klein_health():
            return
        env = dict(os.environ)
        env.pop("ANTHROPIC_API_KEY", None)
        env["KLEIN_PORT"] = str(KLEIN_PORT)
        env["KLEIN_OUT"] = str(OUT_DIR)
        env["KLEIN_IDLE"] = str(KLEIN_IDLE)
        env["HF_HUB_DISABLE_XET"] = "1"   # 抓模型時避開 Xet 空轉（已快取則無影響）
        logf = open("/tmp/klein_worker.log", "a")  # noqa: SIM115
        _worker_proc = subprocess.Popen([MFLUX_PY, KLEIN_WORKER],
                                        stdout=logf, stderr=subprocess.STDOUT, env=env)
        for _ in range(60):               # 等 worker 開始 listen（最多 ~30s）
            if _klein_health():
                return
            time.sleep(0.5)
        raise RuntimeError("本地 klein worker 啟動逾時（看 /tmp/klein_worker.log）")


def _wh_from_aspect(aspect: str, long_edge: int = 1024):
    """把比例字串(如 16:9)換成 width,height；長邊固定 long_edge，對齊 16 的倍數。"""
    try:
        a, b = (int(x) for x in aspect.split(":"))
    except Exception:  # noqa: BLE001
        a, b = 1, 1
    if a >= b:
        w, h = long_edge, round(long_edge * b / a / 16) * 16
    else:
        w, h = round(long_edge * a / b / 16) * 16, long_edge
    return max(256, w), max(256, h)

# 選用鑑權：設了 APP_TOKEN 才要求（公開曝露如 Cloudflare Tunnel 必設；Tailscale 純自用可不設）。
APP_TOKEN = os.environ.get("APP_TOKEN", "")

app = FastAPI(title="image-gen phone backend")


@app.middleware("http")
async def add_no_cache_header(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/index.html", "/sw.js", "/config", "/manifest.webmanifest"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


@app.get("/config")
def get_config():
    """提供手機端當前伺服器硬體規格與支援的模型/尺寸資訊。"""
    import sys
    sys.path.insert(0, str(HERE.parent / "recipes"))
    import local_models as lm
    ram_gb = lm.total_ram_gb()
    is_32gb = ram_gb >= 30
    return {
        "ok": True,
        "machine": "32GB MacBook Pro" if is_32gb else "24GB Mac mini",
        "ram_gb": round(ram_gb, 1),
        "is_32gb": is_32gb,
        "local_models": [
            {
                "id": "local/flux2-klein-9b",
                "label": "本地 9B · 8-bit 極致寫實 (32GB M5, ~40秒)" if is_32gb else "本地 9B · 4-bit 寫實 (24GB Mac mini, ~90秒)"
            },
            {
                "id": "local/flux2-klein-9b-uncensored",
                "label": "本地 9B · 8-bit 無審查 (32GB M5, ~40秒)" if is_32gb else "本地 9B · 4-bit 無審查 (24GB Mac mini, ~90秒)"
            }
        ],
        "default_model": "local/flux2-klein-9b" if is_32gb else "openai/gpt-image-2.5-sunburst",
        "default_resolution": "1K" if is_32gb else "",
    }


# prompt 模型策略（A/B 實測：Sonnet 品質≈Opus 但省額度；Haiku 抽象題/讀圖較弱）。
# 預設 Sonnet，手機可逐張切換；支援本地 Ollama 無審查擴寫（keep_alive=0 隨用即卸）。
OLLAMA_MODEL_MAP = {
    "ollama/qwen3.8": "huihui_ai/qwen3.8-abliterated",
    "ollama/dolphin3": "dolphin-llama3:8b",
}
ALLOWED_PROMPT_MODELS = {"haiku", "sonnet", "opus", "ollama/qwen3.8", "ollama/dolphin3"}
DEFAULT_PROMPT_MODEL = "sonnet"


def ollama_write_prompt(intent: str, ref_paths: list, prompt_model_key: str = "ollama/qwen3.8",
                        image_model: str = DEFAULT_IMAGE_MODEL) -> str:
    """呼叫本機 Ollama 進行無審查英文提示詞擴寫，並以 keep_alive=0 確保立即自 VRAM/RAM 卸載釋放。"""
    model_name = OLLAMA_MODEL_MAP.get(prompt_model_key, prompt_model_key.replace("ollama/", ""))
    key = image_model if image_model in PROMPT_TARGETS else DEFAULT_IMAGE_MODEL
    target, style = PROMPT_TARGETS[key]
    max_words = PROMPT_MAX_WORDS.get(key, 80)

    system_prompt = (
        f"You are an expert uncensored prompt writer for the {target} text-to-image model. "
        f"{style} "
        f"Turn the user's intent into ONE vivid, concrete English prompt under {max_words} words. "
        "Output ONLY the prompt text — no preamble, no markdown, no quotes, no conversational filler."
    )
    user_prompt = f"User intent: {intent}"
    if ref_paths:
        user_prompt += "\nNote: Reference images provided. Keep face, identity, and style consistent with reference."

    payload = {
        "model": model_name,
        "system": system_prompt,
        "prompt": user_prompt,
        "stream": False,
        "keep_alive": 0,
        "options": {
            "temperature": 0.7,
            "num_predict": 256,
        }
    }
    if ref_paths:
        imgs = []
        for p in ref_paths[:2]:
            try:
                with open(p, "rb") as f:
                    imgs.append(base64.b64encode(f.read()).decode("utf-8"))
            except Exception:
                pass
        if imgs:
            payload["images"] = imgs

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request("http://127.0.0.1:11434/api/generate", data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            ans = res.get("response", "").strip()
            # 移除思維鏈 <think>...</think>
            ans = re.sub(r"<think>.*?</think>", "", ans, flags=re.DOTALL).strip()
            if (ans.startswith('"') and ans.endswith('"')) or (ans.startswith("'") and ans.endswith("'")):
                ans = ans[1:-1].strip()
            if not ans:
                raise RuntimeError("Ollama 回傳空字串")
            return ans
    except urllib.error.HTTPError as e:
        err_msg = e.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Ollama 請求失敗 ({e.code}): {err_msg}") from e
    except Exception as e:
        raise RuntimeError(f"Ollama 連線或生成失敗: {e}") from e


def claude_write_prompt(intent: str, ref_paths: list, model: str = DEFAULT_PROMPT_MODEL,
                        image_model: str = DEFAULT_IMAGE_MODEL) -> str:
    """用訂閱跑無頭 `claude -p` 把使用者意圖(+參考圖)寫成生圖 prompt。

    強制 unset ANTHROPIC_API_KEY → 走 claude.ai 訂閱（設了 API key 會蓋掉訂閱、變成計費）。
    有參考圖時加 `--allowedTools Read`，讓 Claude 讀圖做視覺分析（已實測可行）。
    model: haiku/sonnet/opus（白名單外退回預設）；丟參考圖時 haiku 自動升 sonnet（讀圖視覺分析 Haiku 較弱）。
    image_model: 手機選到的生圖模型 → 決定 prompt 風格（見 PROMPT_TARGETS）。
    """
    key = image_model if image_model in PROMPT_TARGETS else DEFAULT_IMAGE_MODEL
    target, style = PROMPT_TARGETS[key]
    instr = (
        f"You are an expert prompt writer for the {target} text-to-image model. "
        f"{style} "
        f"Turn the user's intent into ONE vivid, concrete English prompt under {PROMPT_MAX_WORDS.get(key, 80)} words. "
        "Output ONLY the prompt text — no preamble, no quotes, no explanation.\n\n"
        f"User intent: {intent}"
    )
    if ref_paths:
        instr += " Read these reference image(s) and reflect their style/subject: " + ", ".join(ref_paths)
    m = model if model in ALLOWED_PROMPT_MODELS else DEFAULT_PROMPT_MODEL
    if ref_paths and m == "haiku":
        m = "sonnet"  # 讀參考圖至少用 Sonnet
    cmd = ["claude", "-p", instr, "--model", m, "--output-format", "json"]
    if ref_paths:
        cmd += ["--allowedTools", "Read"]
    # 關鍵：只給 claude「乾淨最小環境」。實測 uvicorn（由 LaunchAgent/背景啟動）繼承的完整環境裡
    # 有某個變數會讓 claude 子行程在極早期就靜默卡死（連 --debug 都吐不出一個字）撐到逾時；剝到
    # 只剩 PATH/HOME/USER 就正常(~4s)，且照樣讀得到登入 Keychain 的訂閱憑證 → 免任何 token、
    # 直接用你 Mac 上的 claude 訂閱。不放 ANTHROPIC_API_KEY → 自然走訂閱（設了會變 API 計費）。
    # start_new_session 讓它脫離 uvicorn 的行程群/訊號處理。
    src = os.environ
    env = {"PATH": src.get("PATH", "/opt/homebrew/bin:/usr/bin:/bin"),
           "HOME": src.get("HOME", ""), "USER": src.get("USER", "")}
    # CLAUDE_CODE_OAUTH_TOKEN 若有設(選用，install-service.sh/啟動器可帶)也透傳；沒設就靠 Keychain。
    for k in ("TMPDIR", "LANG", "LC_ALL", "CLAUDE_CODE_OAUTH_TOKEN"):
        if src.get(k):
            env[k] = src[k]
    # 逾時收短：純文字 40s、有參考圖 90s(讀圖較久)。逾時/失敗由上層接住→退回使用者原文照樣生圖。
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=(90 if ref_paths else 40),
                       env=env, stdin=subprocess.DEVNULL, start_new_session=True)
    if r.returncode != 0:
        raise RuntimeError(f"claude -p 失敗 (rc={r.returncode}): {r.stderr[-300:]}")
    return json.loads(r.stdout)["result"].strip()


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/.well-known/assetlinks.json")
def assetlinks():
    """Digital Asset Links — TWA(APK) 全螢幕驗證用。填好 static/.well-known/assetlinks.json 後生效。"""
    p = HERE / "static" / ".well-known" / "assetlinks.json"
    if p.exists():
        return Response(p.read_text(), media_type="application/json")
    return JSONResponse({"error": "assetlinks not configured"}, status_code=404)


@app.post("/generate")
def generate(
    intent: str = Form(...),
    model: str = Form(DEFAULT_IMAGE_MODEL),
    aspect: str = Form("1:1"),
    resolution: str = Form(""),
    write_prompt: str = Form("true"),
    prompt_model: str = Form(DEFAULT_PROMPT_MODEL),
    refs: list[UploadFile] = File(default=[]),
    x_app_token: str = Header(default=""),
):
    """收 意圖(+參考圖) → (選擇性)claude 寫 prompt → apipass 生圖。

    回**串流 NDJSON**（每行一個事件），讓手機有真進度、不會以為當機：
      {"stage":"prompt","prompt":...}   ← prompt 寫好（約 10–20s，先讓使用者看到字）
      {"stage":"generating"}            ← 開始打 apipass 生圖
      {"stage":"done","ok":true,"image_url":...}  或  {"stage":"error",...}
    """
    # 0) 選用鑑權（APP_TOKEN 有設才檢查）；401 在串流前以一般回應送出
    if APP_TOKEN and x_app_token != APP_TOKEN:
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)

    # 1) 存參考圖到本機暫存（要在進入串流前讀完上傳檔）
    ref_paths = []
    for f in refs or []:
        if not getattr(f, "filename", None):
            continue
        ext = Path(f.filename).suffix or ".png"
        p = OUT_DIR / f"ref_{uuid.uuid4().hex}{ext}"
        p.write_bytes(f.file.read())
        ref_paths.append(str(p))

    def ev(d):
        return json.dumps(d, ensure_ascii=False) + "\n"

    def stream():
        # 2) 寫 prompt（訂閱 claude -p）或直接用使用者輸入。
        #    claude -p 在「.app 背景啟動」的長命服務情境偶爾會卡（讀訂閱憑證碰 Keychain / 冷啟動）。
        #    同步呼叫會讓串流靜默數十秒 → 手機像當機、甚至被 Funnel/行動網路斷線。
        #    對策：放背景執行緒 + 每 4s 心跳保活；失敗或逾時就「退回直接用使用者原文」當 prompt，
        #    確保一定生得出圖（apipass 仍會另外收到參考圖，品質影響有限）。
        if write_prompt.lower() == "true":
            pbox = {}

            def _writep():
                try:
                    if prompt_model.startswith("ollama") or prompt_model in OLLAMA_MODEL_MAP:
                        pbox["prompt"] = ollama_write_prompt(intent, ref_paths, prompt_model, model)
                    else:
                        pbox["prompt"] = claude_write_prompt(intent, ref_paths, prompt_model, model)
                except Exception as e:  # noqa: BLE001
                    pbox["error"] = str(e)

            pt = threading.Thread(target=_writep, daemon=True)
            pt.start()
            waited = 0
            while pt.is_alive():
                pt.join(timeout=4)
                if pt.is_alive():
                    waited += 4
                    yield ev({"stage": "writing_prompt", "waited": waited})  # 心跳：保活
            prompt = pbox.get("prompt") or intent
            if not pbox.get("prompt"):
                # claude 失敗/逾時 → 退回原文，但仍繼續生圖（不再整個中斷）
                label_str = "Qwen 3.8 無審查" if "qwen" in prompt_model else ("Dolphin 無審查" if "dolphin" in prompt_model else "Claude")
                yield ev({"stage": "prompt", "prompt": prompt,
                          "note": f"{label_str} 寫 prompt 沒成功，改用你的原文生圖",
                          "warn": (pbox.get("error") or "")[:200]})
            else:
                yield ev({"stage": "prompt", "prompt": prompt})
        else:
            prompt = intent
            yield ev({"stage": "prompt", "prompt": prompt})

        # 2.5) 本地模型分支（FLUX.2 klein-4B）：隨需拉起 worker → 本機生圖 → 同樣心跳保活。
        #      免 apipass 額度；第一次會等 worker 啟動+載入模型（較久），之後常駐重用。
        if model in LOCAL_MODELS:
            yield ev({"stage": "generating"})
            try:
                ensure_klein_worker()
            except Exception as e:  # noqa: BLE001
                yield ev({"stage": "error", "where": "local_worker", "prompt": prompt, "error": str(e)})
                return
            w, h = _wh_from_aspect(aspect or "1:1", 1024)
            out_name = f"out_{uuid.uuid4().hex}.png"
            lbox = {}

            def _work_local():
                try:
                    is_uncensored = (model == "local/flux2-klein-9b-uncensored")
                    payload = json.dumps({"prompt": prompt, "width": w, "height": h,
                                          "steps": 4, "guidance": 1.0, "images": ref_paths,
                                          "uncensored": is_uncensored,
                                          "out_name": out_name}).encode()
                    rq = urllib.request.Request(f"{KLEIN_URL}/generate", data=payload,
                                                headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(rq, timeout=3600) as r:
                        lbox["result"] = json.loads(r.read())
                except Exception as e:  # noqa: BLE001
                    lbox["error"] = str(e)

            lt = threading.Thread(target=_work_local, daemon=True)
            lt.start()
            waited = 0
            while lt.is_alive():
                lt.join(timeout=4)
                if lt.is_alive():
                    waited += 4
                    yield ev({"stage": "progress", "waited": waited})
            if lbox.get("error"):
                yield ev({"stage": "error", "where": "generate", "prompt": prompt, "error": lbox["error"]})
                return
            res = lbox.get("result") or {}
            if not res.get("ok"):
                yield ev({"stage": "error", "where": "generate", "prompt": prompt,
                          "error": res.get("error", "本地生圖失敗")})
                return
            yield ev({"stage": "done", "ok": True, "prompt": prompt, "image_url": f"/img/{res['filename']}"})
            return

        # 3) apipass 生圖：在背景執行緒跑，等待期間每 4s 送「心跳」事件。
        #    apipass 排隊可能靜默數十秒～數分鐘；不送資料的話 Funnel/行動網路會把閒置連線斷掉
        #    → 手機看到 "Failed to fetch"。心跳讓連線持續有 bytes 流動。
        yield ev({"stage": "generating"})
        out_name = f"out_{uuid.uuid4().hex}.png"
        quality = "high" if model.startswith("openai/") else None
        box = {}

        def _work():
            try:
                box["result"] = generate_apipass(
                    prompt, str(OUT_DIR / out_name), aspect_ratio=(aspect or "1:1"),
                    resolution=(resolution or None), quality=quality,
                    images=(ref_paths or None), model=model,
                )
            except Exception as e:  # noqa: BLE001
                box["error"] = str(e)

        t = threading.Thread(target=_work, daemon=True)
        t.start()
        waited = 0
        while t.is_alive():
            t.join(timeout=4)
            if t.is_alive():
                waited += 4
                yield ev({"stage": "progress", "waited": waited})  # 心跳：保活
        if box.get("error"):
            yield ev({"stage": "error", "where": "generate", "prompt": prompt, "error": box["error"]})
            return
        if not box.get("result"):
            yield ev({"stage": "error", "where": "generate", "prompt": prompt,
                      "error": "apipass 生圖失敗（看後端 log）"})
            return
        yield ev({"stage": "done", "ok": True, "prompt": prompt, "image_url": f"/img/{out_name}"})

    # X-Accel-Buffering:no → 提示代理別緩衝；application/x-ndjson 逐行串流
    return StreamingResponse(stream(), media_type="application/x-ndjson",
                             headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"})


REPO_ROOT = HERE.parent
SUPIR_PY = REPO_ROOT / "venv" / "bin" / "python"
SUPIR_RUNNER = REPO_ROOT / "recipes" / "upscale_supir.py"


@app.post("/upscale")
def upscale(
    image_url: str = Form(None),
    scale: float = Form(2.0),
    prompt: str = Form(""),
    file: UploadFile = File(None),
    x_app_token: str = Header(default=""),
):
    """使用本地 SUPIR (ComfyUI Core native + SDXL Lightning) 進行影像超解析度修復與放大。

    支援：
      1. 手機剛生成的圖片（傳入 image_url，如 /img/out_xxx.png）
      2. 使用者直接從手機相簿上傳的圖片（傳入 file）

    回傳串流 NDJSON 保活心跳：
      {"stage": "init", "message": "準備 SUPIR 放大引擎..."}
      {"stage": "upscaling", "waited": N, "message": "SUPIR 正在修復細節並放大中..."}
      {"stage": "done", "ok": True, "image_url": "/img/supir_xxx.png", "scale": scale}
    """
    if APP_TOKEN and x_app_token != APP_TOKEN:
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)

    input_path = None
    if file and getattr(file, "filename", None):
        ext = Path(file.filename).suffix or ".png"
        input_path = OUT_DIR / f"supir_in_{uuid.uuid4().hex}{ext}"
        input_path.write_bytes(file.file.read())
    elif image_url:
        name = image_url.split("?")[0].rstrip("/").split("/")[-1]
        local_p = OUT_DIR / name
        if local_p.exists() and local_p.is_file():
            input_path = local_p
        else:
            try:
                input_path = OUT_DIR / f"supir_in_{uuid.uuid4().hex}.png"
                urllib.request.urlretrieve(image_url, input_path)
            except Exception as e:
                return JSONResponse({"ok": False, "error": f"無法取得來源圖片: {e}"}, status_code=400)
    else:
        return JSONResponse({"ok": False, "error": "未提供圖片 (image_url 或 file)"}, status_code=400)

    out_name = f"supir_{uuid.uuid4().hex}.png"
    out_path = OUT_DIR / out_name

    def ev(d):
        return json.dumps(d, ensure_ascii=False) + "\n"

    def stream():
        yield ev({"stage": "init", "message": "已接收圖片，正在啟動 SUPIR 放大引擎…"})
        cmd = [
            str(SUPIR_PY),
            str(SUPIR_RUNNER),
            str(input_path),
            "--scale",
            str(scale),
            "--output",
            str(out_path),
        ]
        if prompt.strip():
            cmd.extend(["--prompt", prompt.strip()])

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"

        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        waited = 0
        while proc.poll() is None:
            time.sleep(3)
            waited += 3
            yield ev({
                "stage": "upscaling",
                "waited": waited,
                "message": f"SUPIR 正在修復細節與放大（已進行 {waited} 秒）…",
            })

        ret = proc.returncode
        stdout, _ = proc.communicate()
        if ret != 0 or not out_path.exists():
            err_msg = (stdout or "SUPIR 處理異常")[-300:]
            yield ev({"stage": "error", "error": f"放大失敗 (code {ret}): {err_msg}"})
            return

        yield ev({
            "stage": "done",
            "ok": True,
            "image_url": f"/img/{out_name}",
            "scale": scale,
            "seconds": waited,
        })

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


# 產出圖以 /img/<name> 取回；PWA 靜態檔掛在根目錄（html=True → 根路徑回 index.html）。
# 掛載順序在 /generate /healthz 之後，故不會攔截 API 路由。
app.mount("/img", StaticFiles(directory=str(OUT_DIR)), name="img")
app.mount("/", StaticFiles(directory=str(HERE / "static"), html=True), name="static")
