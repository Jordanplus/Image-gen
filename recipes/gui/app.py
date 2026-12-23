#!/usr/bin/env python3
"""本機生圖介面（只綁 127.0.0.1，外面連不到）。

FLUX 3 需要 mflux ≥0.23，用獨立環境跑，從專案根目錄：
    .venv-mflux25/bin/python recipes/gui/app.py     （或 make gui）

設計重點：
- **模型常駐**：同一組（模型＋有無參考圖）只載入一次，之後每張省掉載入時間。
- **固定用一位虛構成年人物**：參考圖放 `refs/gui_character/`（不進版控），用 `recipes/gui/make_character.py` 產生。
  這個介面不收真人照片；要用自己的照片請走 `recipes/personal/`。沒有參考圖時退回純文字描述。
- 造型／姿勢／光線選項放同資料夾的 `presets.py`。
- 產出的圖可以點圖看原尺寸，或按「放大」用 SeedVR2 放到約 2 倍。
- 只用標準函式庫的 http.server：mflux 的 venv 不必另外裝套件。
- 每張生成前檢查可用記憶體，低於門檻就拒絕，避免整台卡死。
"""
import json
import mimetypes
import os
import queue
import random
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "recipes"))
os.chdir(ROOT)

import local_models as lm  # noqa: E402
import presets  # noqa: E402  同資料夾的選項與提示詞

HOST, PORT = "127.0.0.1", 8770
OUT_ROOT = Path("outputs/personal_style/gui")
# 可用記憶體門檻：32GB M5 下降為 5% 避免誤擋；24GB Mac mini 維持 15% 防線確保不崩潰
MIN_FREE_PCT = 15 if lm.total_ram_gb() < 30 else 5
# 放大上限：SeedVR2 的 resolution 參數指的是「短邊」，不是長邊。
UPSCALE_MAX_PIXELS = 1536 * 2304
UPSCALE_MAX_SCALE = 2.0

MODEL = "flux3-klein"
CHARACTER_DIR = Path("refs/gui_character")  # 虛構人物的參考圖（最多 3 張）

# 尺寸選單：實測秒數見 docs/LOCAL-MODELS.md
SIZES = [
    ("768x1152", "直式 768×1152 ★推薦"),
    ("1024x1024", "方形 1024×1024"),
    ("1152x768", "橫式 1152×768"),
    ("1024x1536", "高解析直式 1024×1536（較慢）"),
    ("1536x1024", "高解析橫式 1536×1024（較慢）"),
]

_state = dict(running=False, message="待命中", queue=0, done=0, total=0, results=[], error=None, started=None, step=0, step_total=0, pct=0)
_lock = threading.Lock()
_loaded = dict(key=None, model=None)
_jobs = queue.Queue()


def _worker():
    """所有生成／放大都跑在同一條執行緒。

    MLX 的陣列綁在「建立它的那條執行緒」的 stream 上：常駐模型若在 A 執行緒載入、換 B 執行緒拿來用，
    第二次生成就會炸 `There is no Stream(cpu, 0) in current thread`（2026-09-16 實測：同一組設定連跑
    兩次必中；之前沒踩到是因為每次都換模型，等於重載一份在新執行緒）。單一 worker 就不會跨執行緒。
    """
    while True:
        kind, payload = _jobs.get()
        try:
            (run_job if kind == "generate" else run_upscale)(payload)
        except Exception as ex:  # noqa: BLE001  worker 不能死，否則之後都不會動
            _set(message="失敗", error=f"{type(ex).__name__}: {ex}")
            with _lock:
                _state["running"] = False
        finally:
            _jobs.task_done()


def _build():
    """頁面版本號＝index.html 的修改時間；頁面和後端不一致就代表瀏覽器拿的是舊版。"""
    return int(Path(__file__).with_name("index.html").stat().st_mtime)


def free_pct():
    try:
        out = subprocess.run(["memory_pressure"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"free percentage:\s*(\d+)%", out)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def get_model(edit):
    """有無參考圖是兩個不同的模型類別；換了才重載（換之前先釋放）。"""
    if _loaded["key"] == edit:
        return _loaded["model"]
    if _loaded["model"] is not None:
        _loaded.update(key=None, model=None)
        lm.free()
    model = lm.load(MODEL, "personal", edit=edit)
    _loaded.update(key=edit, model=model)
    return model


def character_refs():
    """虛構人物的參考圖（照檔名排序）；超過 3 張會印出沒用到的。"""
    files = sorted(p for p in CHARACTER_DIR.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
    if len(files) > 3:
        print(f"ℹ️ {CHARACTER_DIR} 有 {len(files)} 張，只用前 3 張；略過 {[p.name for p in files[3:]]}", flush=True)
    return files[:3]


def prompt_for(job, n_refs):
    return presets.build_prompt(job["outfit"], job["pose"], job["framing"], job["light"], n_refs,
                                custom=job.get("custom_prompt"))


def run_job(job):
    width, height = (int(v) for v in job["size"].split("x"))
    seeds = job["seeds"]
    poses = job["poses"] or ["default"]
    total = len(poses) * len(seeds)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out = OUT_ROOT / f"{stamp}_{MODEL}"
    try:
        refs = character_refs() if job["use_character"] else []
        n_refs = len(refs)
        prompts = {po: prompt_for(dict(job, pose=po), n_refs) for po in poses}
        _set(message="載入模型…" if _loaded["key"] != bool(refs) else "準備生成…", pct=4)
        model = get_model(bool(refs))
        i = 0
        for po in poses:
            for seed in seeds:
                i += 1
                cur_img = i
                pct_mem = free_pct()
                if pct_mem is not None and pct_mem < MIN_FREE_PCT:
                    raise RuntimeError(f"可用記憶體只剩 {pct_mem}%，為避免當機停止生成（已完成 {i - 1} 張）")
                label = presets.POSES[po]["label"]
                lock_text = f"（參考圖 {n_refs} 張）" if n_refs else ""
                base_pct = int(((cur_img - 1) / total) * 100)
                _set(message=f"生成第 {cur_img}/{total} 張{lock_text}（{label}・seed {seed}）…",
                     done=cur_img - 1, total=total, step=0, step_total=0, pct=base_pct)

                def _step_cb(cur_step, total_steps, status_text, img_idx=cur_img):
                    step_fraction = (cur_step / total_steps) if total_steps else 0
                    calc_pct = int(((img_idx - 1 + step_fraction) / total) * 100)
                    _set(message=f"生成第 {img_idx}/{total} 張{lock_text}（{label}・seed {seed}）… {status_text}",
                         done=img_idx - 1, total=total, step=cur_step, step_total=total_steps,
                         pct=min(99, max(0, calc_pct)))

                t0 = time.time()
                img = lm.generate(model, MODEL, prompt=prompts[po], seed=seed, width=width, height=height,
                                  image_paths=refs or None, step_callback=_step_cb)
                path = lm.save(img, out / (f"{seed}.png" if po == "default" else f"{po}_{seed}.png"))
                rec = dict(seed=seed, seconds=round(time.time() - t0, 1),
                           url=f"/outputs/{path.relative_to('outputs')}", path=str(path), outfit=presets.OUTFITS[job["outfit"]]["label"],
                           light=job["light"], pose=po, pose_label=label, framing=job["framing"], model=MODEL,
                           size=job["size"], ref_count=n_refs, prompt=prompts[po])
                with _lock:
                    _state["results"].insert(0, rec)
                (out / "results.json").write_text(json.dumps(_state["results"][:total], ensure_ascii=False, indent=1),
                                                  encoding="utf-8")
                _set(done=i, total=total, pct=int((i / total) * 100))
        _set(message=f"完成 {total} 張", done=total, total=total, step=0, step_total=0, pct=100)
    except Exception as ex:  # noqa: BLE001
        _set(message="失敗", error=f"{type(ex).__name__}: {ex}")
    finally:
        lm.free()
        with _lock:
            _state["running"] = False


def upscale_resolution(w, h):
    """依原圖尺寸算 SeedVR2 的 resolution（＝短邊），回傳 (短邊, 預估輸出尺寸)。"""
    scale = min(UPSCALE_MAX_SCALE, (UPSCALE_MAX_PIXELS / (w * h)) ** 0.5)
    short = max(min(w, h), int(min(w, h) * scale))
    k = short / min(w, h)
    return short, (int(w * k) // 2 * 2, int(h * k) // 2 * 2)


def run_upscale(src_rel):
    """把介面產出的某一張用 SeedVR2 放大約 2 倍。"""
    try:
        root = OUT_ROOT.resolve()
        src = Path(src_rel).resolve()
        if root not in src.parents or not src.is_file():
            raise RuntimeError("只能放大這個介面產出的圖")
        pct = free_pct()
        if pct is not None and pct < MIN_FREE_PCT:
            raise RuntimeError(f"可用記憶體只剩 {pct}%，先關掉一些程式再放大")
        # 兩個模型不能同時放在記憶體，先釋放生圖模型（下一張生成會重新載入）
        _set(message="釋放生圖模型，載入放大模型…", pct=10)
        _loaded.update(key=None, model=None)
        lm.free()
        from PIL import Image
        with Image.open(src) as im:
            resolution, target = upscale_resolution(*im.size)
        t0 = time.time()
        model = lm.load("seedvr2-3b", "personal", low_ram=True, single_run=True)
        _set(message=f"放大中（目標 {target[0]}×{target[1]}）…", pct=30)
        img = lm.to_pil(model.generate_image(seed=0, image_path=str(src), resolution=resolution)).convert("RGB")
        model = None
        dst = lm.save(img, src.with_name(f"{src.stem}_x{img.width}.png"))
        with _lock:
            for r in _state["results"]:
                if Path(r["path"]).resolve() == src:
                    r.update(up_url=f"/outputs/{dst.relative_to(Path('outputs').resolve())}",
                             up_size=f"{img.width}×{img.height}")
        _set(message=f"放大完成 {img.width}×{img.height}（{time.time() - t0:.0f} 秒）", pct=100)
    except Exception as ex:  # noqa: BLE001
        _set(message="放大失敗", error=f"{type(ex).__name__}: {ex}")
    finally:
        lm.free()
        with _lock:
            _state["running"] = False


def _set(**kw):
    with _lock:
        _state.update(kw)


def gallery(limit=60):
    """列出過去的產出（最新的在前）。"""
    items = []
    for p in sorted(OUT_ROOT.glob("*/*.png"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        items.append(dict(url=f"/outputs/{p.relative_to('outputs')}", name=p.parent.name + "/" + p.name,
                          seconds=None, seed=p.stem))
    return items


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            # 瀏覽器快取住舊頁面會很難察覺（2026-09-16：使用者用舊頁面選姿勢，新版後端收不到而靜靜跑成預設），
            # 所以一律不給快取，並把版本號（index.html 的修改時間）塞進頁面，跟 /api/status 比對。
            src = Path(__file__).with_name("index.html")
            html = src.read_text(encoding="utf-8").replace("__BUILD__", str(_build())).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store, must-revalidate")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif path == "/api/options":
            opts = lambda d: [dict(key=k, label=v["label"]) for k, v in d.items()]  # noqa: E731
            self._json(200, dict(
                hardware=f"{lm.total_ram_gb():.0f}GB · FLUX 3 Klein 8-bit",
                outfits=opts(presets.OUTFITS), poses=opts(presets.POSES), framings=opts(presets.FRAMINGS),
                lights=opts(presets.LIGHTS), sizes=[dict(key=k, label=v) for k, v in SIZES],
                character=[f"/character/{p.name}" for p in character_refs()]))
        elif path == "/api/status":
            with _lock:
                self._json(200, dict(_state, free_pct=free_pct(), build=_build()))
        elif path == "/api/gallery":
            self._json(200, dict(items=gallery()))
        elif path.startswith("/character/"):
            rel = path[len("/character/"):]
            f = CHARACTER_DIR / rel
            if not f.is_file() or ".." in path:
                self._json(404, dict(error="找不到參考檔案"))
                return
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif path.startswith("/outputs/"):
            f = Path("outputs") / path[len("/outputs/"):]
            if not f.is_file() or ".." in path:
                self._json(404, dict(error="找不到檔案"))
                return
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(f.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self._json(404, dict(error="沒有這個路徑"))

    @staticmethod
    def _job(body):
        """把頁面送來的設定轉成工作；未知的選項直接報錯，不默默換成預設。"""
        poses = body.get("poses") or ["stand"]
        job = dict(outfit=body["outfit"], pose=poses[0], poses=poses, framing=body.get("framing", "full"),
                   light=body.get("light", "daylight"), size=body.get("size", SIZES[0][0]),
                   custom_prompt=(body.get("custom_prompt") or "").strip() or None)
        for value, table in ((job["outfit"], presets.OUTFITS), (job["framing"], presets.FRAMINGS),
                             (job["light"], presets.LIGHTS), *((p, presets.POSES) for p in poses)):
            if value not in table:
                raise ValueError(f"未知的選項 {value!r}")
        if job["size"] not in dict(SIZES):
            raise ValueError(f"未知的尺寸 {job['size']!r}")
        return job

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self._json(400, dict(error="請求格式錯誤"))
            return
        if self.path == "/api/prompt":
            try:
                n_refs = len(character_refs()) if body.get("use_character", True) else 0
                self._json(200, dict(prompt=prompt_for(self._job(body), n_refs)))
            except ValueError as ex:
                self._json(200, dict(error=str(ex)))
            except KeyError as ex:
                self._json(400, dict(error=f"未知的設定 {ex}"))
            return
        if self.path == "/api/upscale":
            with _lock:
                if _state["running"]:
                    self._json(409, dict(error="已經有工作在跑，等它跑完"))
                    return
                _state.update(running=True, message="排隊中…", error=None, done=0, total=0, started=time.time())
            _jobs.put(("upscale", body.get("path", "")))
            self._json(200, dict(ok=True))
            return
        if self.path == "/api/generate":
            # 先驗完輸入再把狀態設成執行中，否則壞輸入會讓介面卡在「執行中」
            try:
                job = self._job(body)
                seeds = [int(x) for x in re.split(r"[,\s]+", (body.get("seeds") or "").strip()) if x]
                seeds = seeds or [random.randint(1, 2**31 - 1) for _ in range(int(body.get("count", 1)))]
            except (KeyError, ValueError) as ex:
                self._json(400, dict(error=f"設定不正確：{ex}"))
                return
            job.update(seeds=seeds, use_character=body.get("use_character", True))
            with _lock:
                if _state["running"]:
                    self._json(409, dict(error="已經有一張在生成，等它跑完"))
                    return
                _state.update(running=True, message="排隊中…", error=None, done=0, started=time.time(),
                              total=len(seeds) * len(job["poses"]))
            _jobs.put(("generate", job))
            self._json(200, dict(ok=True, seeds=seeds))
            return
        if self.path == "/api/shutdown":
            self._json(200, dict(ok=True, message="伺服器正在安全關閉…"))
            def _stop():
                time.sleep(0.5)
                os._exit(0)
            threading.Thread(target=_stop, daemon=True).start()
            return
        self._json(404, dict(error="沒有這個路徑"))


def main():
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    url = f"http://{HOST}:{PORT}/"
    print(f"本機生圖介面：{url}（只綁 127.0.0.1，外面連不到）")
    print(f"造型 {len(presets.OUTFITS)} 種、虛構人物參考圖 {len(character_refs())} 張；產出在 {OUT_ROOT}")
    threading.Thread(target=_worker, daemon=True).start()
    if os.environ.get("GUI_NO_OPEN") != "1":
        subprocess.Popen(["open", url])
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
