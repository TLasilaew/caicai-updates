#!/usr/bin/env python3
"""菜菜服务器自动更新。只更新 /root/caicai-5min-supplement 里的脚本和配置。
不改 /root/server-5min-monitors，不改 crontab，不覆盖已有的 webhook.env。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tarfile
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path("/root/caicai-5min-supplement")
UPDATER = Path("/root/caicai-updater")
SOURCE = UPDATER / "source.env"
STATE = UPDATER / "installed.json"
LOG = UPDATER / "update.log"
SH = ZoneInfo("Asia/Shanghai")
UA = "Mozilla/5.0 (caicai-updater)"
ALLOWED = {"caicai_supplement.py", "config.json", "cron.example", "webhook.env.example", "部署说明.md"}


def log(msg: str) -> None:
    UPDATER.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).astimezone(SH).strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{now} CST] {msg}"
    print(line)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_source() -> str:
    if not SOURCE.is_file():
        raise SystemExit("missing source.env")
    for line in SOURCE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("UPDATE_MANIFEST_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("UPDATE_MANIFEST_URL missing")


def fetch(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    manifest_url = load_source()
    manifest = json.loads(fetch(manifest_url).decode("utf-8"))
    version = str(manifest.get("version") or "")
    package_url = str(manifest.get("package_url") or "")
    expect = str(manifest.get("sha256") or "").lower()
    if not version or not package_url or len(expect) != 64:
        log("manifest incomplete")
        return 1
    installed = {}
    if STATE.is_file():
        try:
            installed = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            installed = {}
    if installed.get("version") == version and installed.get("sha256") == expect:
        log(f"already current version={version}")
        return 0
    blob = fetch(package_url, timeout=60)
    got = sha256(blob)
    if got != expect:
        log(f"sha256 mismatch version={version}")
        return 1
    ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "pkg.tar.gz"
        archive.write_bytes(blob)
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(tmp, filter="data")
        src = Path(tmp) / "caicai-5min-supplement"
        if not src.is_dir():
            log("package missing caicai-5min-supplement/")
            return 1
        copied = []
        for name in ALLOWED:
            item = src / name
            if item.is_file():
                shutil.copy2(item, ROOT / name)
                copied.append(name)
        if "caicai_supplement.py" not in copied:
            log("package missing caicai_supplement.py")
            return 1
    STATE.write_text(json.dumps({"version": version, "sha256": expect}, ensure_ascii=False) + "\n", encoding="utf-8")
    log(f"updated version={version} files={','.join(copied)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
