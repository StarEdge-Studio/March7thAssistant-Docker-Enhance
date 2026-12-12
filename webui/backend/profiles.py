"""只访问指定的 Chromium 用户目录，不加载 WebUI 的账号数据库。"""

import json
import logging
import os
import re
import time
from pathlib import Path

import psutil

from webui.backend.storage import atomic_write


def prepare_profile(profile: Path):
    # 不能趁浏览器运行时重置 Preferences 或删除锁。Chromium 自己创建新文件。
    expected = os.path.normcase(str(profile.resolve()))
    for proc in psutil.process_iter(["cmdline"]):
        args = proc.info["cmdline"] or []
        if any(
            arg.startswith("--user-data-dir=")
            and os.path.normcase(os.path.abspath(arg.partition("=")[2])) == expected
            for arg in args
        ):
            raise RuntimeError("此账号的浏览器仍在运行，请稍后再试")

    profile.mkdir(parents=True, exist_ok=True)
    for file in (profile / "Local State", profile / "Default/Preferences"):
        try:
            if isinstance(json.loads(file.read_text(encoding="utf-8")), dict):
                continue
        except FileNotFoundError:
            continue
        except ValueError:
            pass
        backup = file.with_name(f"{file.name}.{time.time_ns()}.broken")
        file.rename(backup)
        logging.warning("已备份损坏的浏览器配置 %s", backup)
        atomic_write(file, "{}")


def extract_profile_identity(profile_dir: str) -> dict[str, str]:
    """从浏览器 Profile 的 Local Storage (LevelDB) 中提取已登录的米哈游通行证 AID 与游戏 UID。"""
    result = {"mihoyo_aid": "", "game_uid": ""}
    leveldb_dir = os.path.join(profile_dir, "Default", "Local Storage", "leveldb")
    if not os.path.exists(leveldb_dir):
        return result

    aid_patterns = [
        re.compile(rb'"accountId"\s*:\s*"([1-9]\d{4,12})"'),
        re.compile(rb"PAYMENT_ABTEST([1-9]\d{4,12})"),
        re.compile(rb'"app_login_session"\s*:\s*"[0-9a-fA-F-]+_([1-9]\d{4,12})_\d+"'),
        re.compile(rb'"aid"\s*:\s*"([1-9]\d{4,12})"'),
    ]
    uid_patterns = [
        re.compile(rb'"role_id"\s*:\s*"(\d{9})"'),
        re.compile(rb'"game_uid"\s*:\s*"(\d{9})"'),
    ]

    try:
        files = [os.path.join(leveldb_dir, fn) for fn in os.listdir(leveldb_dir) if fn.endswith((".ldb", ".log"))]
        files.sort(key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)
    except OSError:
        return result

    for fp in files:
        try:
            with open(fp, "rb") as f:
                raw = f.read()
        except OSError:
            continue

        if not result["mihoyo_aid"]:
            for pat in aid_patterns:
                matches = pat.findall(raw)
                if matches:
                    result["mihoyo_aid"] = matches[-1].decode("ascii", errors="ignore")
                    break

        if not result["game_uid"]:
            for pat in uid_patterns:
                matches = pat.findall(raw)
                if matches:
                    result["game_uid"] = matches[-1].decode("ascii", errors="ignore")
                    break

        if result["mihoyo_aid"] and result["game_uid"]:
            break

    return result
