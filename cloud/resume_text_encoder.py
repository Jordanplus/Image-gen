#!/usr/bin/env python3
"""斷點續傳下載 darknight9121 無審查 Text Encoder (15.26 GB)，
並建立 Hugging Face 標準快取 snapshot 結構。"""
import os
import sys
import time
import urllib.request
from pathlib import Path

REPO_ID = "darknight9121/FLUX.2-klein-base-9B-bucket-uncensored"
COMMIT_SHA = "3bfbda10423059381f3cdfdc9ffb6f037083d64a"
BLOB_HASH = "2bb97dcc052d0b9a4e2a9953229f2ea83cfa0d58c2310391279f16cad931c4ba"
EXPECTED_SIZE = 16381516808
URL = f"https://huggingface.co/{REPO_ID}/resolve/main/text_encoder/model.safetensors"

HUB_CACHE = Path.home() / ".cache" / "huggingface" / "hub" / f"models--{REPO_ID.replace('/', '--')}"
BLOB_DIR = HUB_CACHE / "blobs"
SNAPSHOT_DIR = HUB_CACHE / "snapshots" / COMMIT_SHA / "text_encoder"
REFS_DIR = HUB_CACHE / "refs"

BLOB_DIR.mkdir(parents=True, exist_ok=True)
SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
REFS_DIR.mkdir(parents=True, exist_ok=True)

final_blob = BLOB_DIR / BLOB_HASH
part_file = BLOB_DIR / f"{BLOB_HASH}.part"
symlink_target = SNAPSHOT_DIR / "model.safetensors"

if final_blob.exists() and final_blob.stat().st_size == EXPECTED_SIZE:
    print(f"✓ 完整 Blob 已存在: {final_blob} ({final_blob.stat().st_size} bytes)")
else:
    # 尋找任何殘留的 .incomplete 檔案整併
    if not part_file.exists():
        incompletes = list(BLOB_DIR.glob(f"{BLOB_HASH}*.incomplete"))
        if incompletes:
            incompletes[0].rename(part_file)
            print(f"找到先前的暫存檔，改名接續: {part_file}")

    cur_size = part_file.stat().st_size if part_file.exists() else 0
    print(f"開始續傳：已下載 {cur_size / (1024**3):.2f} GB / {EXPECTED_SIZE / (1024**3):.2f} GB ({cur_size/EXPECTED_SIZE*100:.1f}%)")

    retry_count = 0
    while cur_size < EXPECTED_SIZE:
        try:
            req = urllib.request.Request(URL, headers={
                "User-Agent": "Mozilla/5.0",
                "Range": f"bytes={cur_size}-"
            })
            with urllib.request.urlopen(req, timeout=30) as resp, open(part_file, "ab") as f:
                last_time = time.time()
                bytes_since = 0
                chunk_size = 1024 * 1024 * 4  # 4MB chunks
                while True:
                    chunk = resp.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    cur_size += len(chunk)
                    bytes_since += len(chunk)
                    now = time.time()
                    if now - last_time >= 5.0:
                        speed_mb = (bytes_since / (now - last_time)) / (1024 * 1024)
                        pct = (cur_size / EXPECTED_SIZE) * 100
                        eta_sec = (EXPECTED_SIZE - cur_size) / (speed_mb * 1024 * 1024) if speed_mb > 0 else 0
                        print(f"進度: {cur_size / (1024**3):.2f}/{EXPECTED_SIZE / (1024**3):.2f} GB ({pct:.1f}%) | 速度: {speed_mb:.2f} MB/s | 剩餘: {eta_sec/60:.1f} 分鐘", flush=True)
                        last_time = now
                        bytes_since = 0
        except Exception as e:
            retry_count += 1
            print(f"下載中斷 ({e})，3 秒後重試 ({retry_count}/20)...", flush=True)
            time.sleep(3)
            if part_file.exists():
                cur_size = part_file.stat().st_size
            if retry_count > 20:
                print("超過最大重試次數，退出", flush=True)
                sys.exit(1)

    print(f"✓ 下載完成！正在重新命名為 Blob: {final_blob.name}")
    part_file.rename(final_blob)

# 建立快取軟連結
(REFS_DIR / "main").write_text(COMMIT_SHA)
if symlink_target.is_symlink() or symlink_target.exists():
    symlink_target.unlink()
# 相對路徑: ../../blobs/<hash>
os.symlink(f"../../blobs/{BLOB_HASH}", symlink_target)
print(f"✓ 軟連結已就緒: {symlink_target} -> ../../blobs/{BLOB_HASH}")
print("✓ 無審查 Text Encoder 安裝成功！")
