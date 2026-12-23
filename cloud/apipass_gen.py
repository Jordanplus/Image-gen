#!/usr/bin/env python3
"""apipass.dev (task-based) gpt-image-2.6 / nano-banana-3 等模型的 adapter。

apipass.dev 是雲端影像的非同步轉售包裝：createTask → 輪詢 recordInfo → 取回 CDN 圖 URL，
與官方同步 schema 不同，故獨立成此 adapter。`generate_apipass()` 可被 generate_image.py
的 apipass 後端 import 重用（本機 ComfyUI 之外的「線上路線」）。

只依賴標準庫 + Pillow（urllib 走 HTTP，無需 SDK）。金鑰讀 APIPASS_API_KEY（或舊名 APIPASS_KEY），
預設集中於 /Users/mcgradymac/claude_prjs/apipass.env（被 generate_image.py 自動載入）。

CLI：
  export APIPASS_API_KEY=<apk_...>
  python apipass_gen.py --prompt-file p.txt -o out.png [--aspect 1:1] [--resolution 4K] [-r ref.png] [--opt background=transparent]
"""
import argparse
import base64
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request

# 金鑰自動載入：先讀 cwd 的 .env，再讀集中式 apipass.env（與 generate_image.py 一致，
# 讓本 adapter 單獨執行時也能用「apipass 環境」，無需手動 export APIPASS_API_KEY）。
APIPASS_ENV = "/Users/mcgradymac/claude_prjs/apipass.env"
try:
    from dotenv import load_dotenv
    load_dotenv()
    if os.path.exists(APIPASS_ENV):
        load_dotenv(APIPASS_ENV)
except ImportError:
    pass

API_BASE = "https://api.apipass.dev"
CREATE_PATH = "/api/v1/jobs/createTask"
RECORD_PATH = "/api/v1/jobs/recordInfo"
DEFAULT_MODEL = "openai/gpt-image-2.6-sunburst"

# 每個模型在 apipass 的輸入欄位名稱都不同，送錯欄位時參考圖可能被靜靜忽略。
# 出處：各模型頁 https://apipass.dev/model/<系列>/<標識>（2026-12-23 查）。由上往下比對前綴，第一個符合的生效。
#   refs／max_refs：參考圖欄位與張數上限；aspect：比例欄位；upper：解析度送大寫（1K）或小寫（1k）；
#   resolutions：可用解析度；quality：收不收 quality 欄位。
_OLD = dict(refs="images", max_refs=5, aspect="aspect_ratio", upper=False, resolutions=("1K", "2K", "4K"), quality=True)
MODEL_FIELDS = (
    ("openai/gpt-image-2.6", {**_OLD, "refs": "input_urls", "max_refs": 16}),
    ("openai/gpt-image-2.5", {**_OLD, "refs": "input_urls", "max_refs": 16, "quality": False}),
    ("google/nano-banana-3", {**_OLD, "refs": "image_urls", "max_refs": 14, "aspect": "size", "upper": True,
                              "resolutions": ("1K", "2K", "4K", "8K"), "quality": False}),
    ("google/nano-banana-pro", {**_OLD, "refs": "image_input", "max_refs": 8, "upper": True, "quality": False}),
    ("google/nano-banana-", {**_OLD, "refs": "image_input", "max_refs": 14, "upper": True, "quality": False}),
)
# 這三個是處理既有圖片的工具（輸入 image_url、可能回傳多張），欄位和生圖完全不同，這支 adapter 沒有接。
UNSUPPORTED = ("google/nano-banana-3-segment", "google/nano-banana-3-layer-decomposition", "google/nano-banana-3-upscale")


def model_fields(model):
    return next((f for prefix, f in MODEL_FIELDS if model.startswith(prefix)), _OLD)


IMG_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")
DONE_BAD = {"fail", "failed", "error", "cancelled", "canceled", "timeout"}


def _key():
    k = os.environ.get("APIPASS_API_KEY") or os.environ.get("APIPASS_KEY") or ""
    if len(k) < 20:
        raise RuntimeError("APIPASS_API_KEY 未設定或過短（export APIPASS_API_KEY=<apk_...>）")
    return k


def _req(path, body=None, method="GET"):
    url = API_BASE + path
    data = json.dumps(body).encode() if body is not None else None
    # Cloudflare 會擋 urllib 預設的 User-Agent（HTTP 403，error code 1010），必須自訂
    headers = {"Authorization": f"Bearer {_key()}", "User-Agent": "imagegen-client/1.0"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:  # 把伺服器說的原因帶出來，不然只看得到狀態碼
        e.msg = f"{e.msg}：{e.read().decode(errors='replace')[:300]}"
        raise


# recordInfo 會「原樣回吐輸入」於這些 key（含我們送進去的參考圖 base64）→ 找結果時必須跳過，
# 否則會把輸入參考圖誤當成輸出（造成「回傳同一張圖」）。
_ECHO_KEYS = {"param", "params", "input", "request", "parameters", "payload"}


def _walk(obj, skip=()):
    """走訪 JSON 樹所有 (key, value)；遇到看似內嵌 JSON 的字串會展開再走（如 resultJson）。
    skip 內的 key 之子樹整個略過（用於排除回吐的輸入參數）。"""
    stack = [(None, obj)]
    while stack:
        k, v = stack.pop()
        if isinstance(k, str) and k.lower() in skip:
            continue
        if isinstance(v, dict):
            for kk, vv in v.items():
                stack.append((kk, vv))
        elif isinstance(v, list):
            for item in v:
                stack.append((k, item))
        elif isinstance(v, str):
            yield k, v
            s = v.strip()
            if s[:1] in "{[" and len(s) > 2:
                try:
                    stack.append((k, json.loads(s)))
                except Exception:
                    pass


def _find_task_id(resp):
    for k, v in _walk(resp):
        if k and k.lower() in ("taskid", "task_id", "id", "jobid", "job_id") and isinstance(v, str) and v:
            return v
    return None


def _find_state(resp):
    for k, v in _walk(resp):
        if k and k.lower() in ("state", "status", "taskstatus", "successflag", "flag") and isinstance(v, (str, int)):
            return str(v).lower()
    return None


def _find_image(resp):
    """回傳 ('url', str) 或 ('b64', bytes) 或 None。跳過回吐輸入（_ECHO_KEYS）避免抓到輸入參考圖。"""
    for k, v in _walk(resp, skip=_ECHO_KEYS):
        if isinstance(v, str):
            low = v.lower()
            if low.startswith("http") and (any(e in low for e in IMG_EXT) or "cdn.apipass" in low or "results/task" in low):
                return ("url", v)
            if low.startswith("data:image"):
                return ("b64", base64.b64decode(v.split(",", 1)[1]))
            if len(v) > 5000 and k and "base64" in k.lower():
                try:
                    return ("b64", base64.b64decode(v))
                except Exception:
                    pass
    return None


def _download_bytes(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def _save_image(data, output_filename):
    """依 output 副檔名正規化格式存檔（apipass 常回 JPEG；避免副檔名與內容不符）。"""
    if output_filename.lower().endswith((".gif", ".svg")):  # 動畫與向量圖重新編碼會壞掉，原樣存
        with open(output_filename, "wb") as f:
            f.write(data)
        return len(data)
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    ext = os.path.splitext(output_filename)[1].lower()
    if ext in (".jpg", ".jpeg"):
        img.convert("RGB").save(output_filename, "JPEG", quality=95)
    elif ext == ".webp":
        img.save(output_filename, "WEBP", quality=95)
    else:  # .png 等 → 依副檔名推斷
        img.save(output_filename)
    return os.path.getsize(output_filename)


def _image_ref(p):
    """本地檔 → data URI base64；已是 http(s) URL 則原樣傳。供 input.images / input.input_urls（Identity Lock）。"""
    if isinstance(p, str) and p.lower().startswith("http"):
        return p
    ap = os.path.abspath(os.path.expanduser(p))
    ext = (os.path.splitext(ap)[1].lower().lstrip(".") or "png")
    mime = {"jpg": "jpeg"}.get(ext, ext)
    with open(ap, "rb") as f:
        b = base64.b64encode(f.read()).decode()
    return f"data:image/{mime};base64,{b}"


def generate_apipass(prompt, output_filename, aspect_ratio="1:1", resolution=None,
                     quality=None, images=None, model=DEFAULT_MODEL, base64_output=False,
                     poll=6, max_wait=600, log=print, options=None):
    """apipass 文生圖 / 圖生圖。成功回傳 output_filename，失敗回傳 None。

    resolution: None/"1K"/"2K"/"4K"/"8K"（8K 只有 nano-banana-3）→ apipass input.resolution。
    quality:    None/"low"/"medium"/"high" → apipass input.quality（不收這個欄位的模型自動略過）。
    images:     參考圖清單（本地路徑或 URL；張數上限與欄位名稱依模型，見 MODEL_FIELDS）。
    options:    其他欄位原樣併入 input，如 {"background": "transparent"}、{"output_format": "gif", "frame_count": 12}。
    """
    try:
        _key()
    except RuntimeError as e:
        log(f"錯誤：{e}")
        return None

    if model.startswith(UNSUPPORTED):
        log(f"❌ {model} 是圖片處理工具，這支 adapter 還沒接（見 APIPASS-MODELS.md）。")
        return None
    fields = model_fields(model)
    if resolution and resolution.upper() not in fields["resolutions"]:
        log(f"❌ {model} 不支援 {resolution}，可用：{'/'.join(fields['resolutions'])}")
        return None
    inp = {
        "prompt": prompt,
        fields["aspect"]: aspect_ratio or "1:1",
    }
    if fields is _OLD:  # 其他模型的文件沒列這個欄位，不送
        inp["enable_base64_output"] = bool(base64_output)
    if resolution:
        inp["resolution"] = resolution.upper() if fields["upper"] else resolution.lower()
    if quality and fields["quality"]:
        inp["quality"] = quality
    ref_key = fields["refs"]
    if images:
        if len(images) > fields["max_refs"]:
            log(f"⚠️ {model} 最多 {fields['max_refs']} 張參考圖，略過後面 {len(images) - fields['max_refs']} 張")
        refs = []
        for p in images[:fields["max_refs"]]:
            try:
                refs.append(_image_ref(p))
            except Exception as e:
                log(f"⚠️ 參考圖載入失敗 {p}: {e}")
        if not refs:
            log("❌ 要求參考圖但 0 張載入成功 — 中止。")
            return None
        inp[ref_key] = refs
        log(f"🖼️ Identity Lock：{len(refs)} 張參考圖 (input.{ref_key})")
    inp.update(options or {})
    body = {"model": model, "input": inp}
    log(f"🚀 apipass createTask → {model} / aspect={aspect_ratio or '1:1'} / "
        f"res={resolution or '預設'} / quality={inp.get('quality') or ('預設' if fields['quality'] else '不適用')} / "
        f"refs={len(inp.get(ref_key, []))}")
    try:
        create = _req(CREATE_PATH, body=body, method="POST")
    except Exception as e:
        log(f"💥 createTask 失敗：{e}")
        return None
    task_id = _find_task_id(create)
    if not task_id:
        log(f"❌ 找不到 taskId；createTask 回應：{json.dumps(create, ensure_ascii=False)[:400]}")
        return None
    log(f"🆔 taskId = {task_id}")

    waited = 0
    while waited < max_wait:
        time.sleep(poll)
        waited += poll
        try:
            info = _req(f"{RECORD_PATH}?taskId={task_id}", method="GET")
        except urllib.error.HTTPError:
            try:
                info = _req(RECORD_PATH, body={"taskId": task_id}, method="POST")
            except Exception as e:
                log(f"💥 recordInfo 失敗：{e}")
                return None
        img = _find_image(info)
        if img:
            kind, val = img
            try:
                data = _download_bytes(val) if kind == "url" else val
                if kind == "url":
                    log(f"🔗 結果 URL: {val}")
                n = _save_image(data, output_filename)
            except Exception as e:
                log(f"💥 下載/儲存失敗：{e}")
                return None
            log(f"✅ 已儲存 {n} bytes → {output_filename}")
            return output_filename
        state = _find_state(info)
        if state and any(b in state for b in DONE_BAD):
            log(f"❌ 任務失敗 state={state}；回應：{json.dumps(info, ensure_ascii=False)[:500]}")
            return None
        log(f"⏳ {waited}s… state={state}")
    log("❌ 逾時未取得結果。")
    return None


def parse_options(pairs):
    """把 ["background=transparent", "frame_count=12"] 轉成 dict；值能當 JSON 解讀就轉型，否則當字串。"""
    out = {}
    for pair in pairs or []:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise ValueError(f"--opt 要寫成 欄位=值，收到 {pair!r}")
        try:
            out[key] = json.loads(value)
        except ValueError:
            out[key] = value
    return out


def main():
    ap = argparse.ArgumentParser(description="apipass.dev gpt-image-2.6 / nano-banana-3 adapter")
    ap.add_argument("-p", "--prompt")
    ap.add_argument("--prompt-file")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--aspect", default="1:1")
    ap.add_argument("-q", "--resolution", choices=["1K", "2K", "4K", "8K"], default=None,
                    help="解析度（8K 只有 google/nano-banana-3）")
    ap.add_argument("--quality", choices=["low", "medium", "high"], default=None,
                    help="apipass input.quality（gpt-image-2.6／2；不收的模型會略過）")
    ap.add_argument("-r", "--ref", nargs="+", default=None,
                    help="參考圖（本地路徑或 URL；上限依模型：gpt-image-2.6 16 張、nano-banana-3 14 張）")
    ap.add_argument("--opt", action="append", metavar="欄位=值",
                    help="模型的其他功能，可重複，如 --opt background=transparent（見 README）")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--base64", action="store_true")
    ap.add_argument("--poll", type=int, default=6)
    ap.add_argument("--max-wait", type=int, default=600)
    args = ap.parse_args()

    prompt = args.prompt
    if args.prompt_file:
        with open(args.prompt_file, encoding="utf-8") as f:
            prompt = f.read().strip()
    if not prompt:
        sys.exit("❌ 需要 -p 或 --prompt-file")

    ok = generate_apipass(prompt, args.output, aspect_ratio=args.aspect, resolution=args.resolution,
                          quality=args.quality, images=args.ref, model=args.model,
                          base64_output=args.base64, poll=args.poll, max_wait=args.max_wait,
                          options=parse_options(args.opt))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
