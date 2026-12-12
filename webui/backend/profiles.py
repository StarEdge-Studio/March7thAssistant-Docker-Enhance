"""只访问指定的 Chromium 用户目录，不加载 WebUI 的账号数据库。"""

import json
import logging
import os
import re
import tempfile
import time
import zipfile
from pathlib import Path

import psutil

from webui.backend.storage import atomic_write

LOCAL_STORAGE_LIMIT = 5 * 1024 * 1024
LOCAL_STORAGE_BACKUP = "leveldb.before-cleanup.zip"


def ensure_profile_idle(profile: Path):
    """重置、修复和清理仅限本账号未被浏览器占用的目录。"""
    if profile.resolve() == Path.cwd() or profile.is_symlink() or profile.is_junction():
        raise ValueError("浏览器目录必须是独立的账号目录")
    expected = os.path.normcase(str(profile.resolve()))
    for proc in psutil.process_iter(["cmdline"]):
        args = proc.info["cmdline"] or []
        for i, arg in enumerate(args):
            if arg.startswith("--user-data-dir="):
                value = arg.partition("=")[2]
            elif arg == "--user-data-dir" and i + 1 < len(args):
                value = args[i + 1]
            else:
                continue
            if os.path.normcase(os.path.abspath(value.strip('"'))) == expected:
                raise RuntimeError("此账号的浏览器仍在运行，请稍后再试")


def _directory(parent: Path, name: str) -> Path:
    path = parent / name
    if path.is_symlink() or path.is_junction():
        raise ValueError(f"浏览器目录不能指向其他目录：{path}")
    return path


def _repair_json(file: Path, *, required: bool):
    if file.is_symlink() or file.is_junction():
        raise ValueError(f"浏览器配置不能使用链接：{file}")
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        if not required or isinstance(data, dict):
            return
    except FileNotFoundError:
        if required:
            atomic_write(file, "{}")
        return
    except ValueError:
        pass
    backup = file.with_name(f"{file.name}.{time.time_ns()}.broken")
    file.rename(backup)
    logging.warning("已备份损坏的浏览器配置 %s", backup)
    if required:
        atomic_write(file, "{}")


def _backup_leveldb(profile: Path, files: list[Path]):
    # 一起保留 CURRENT、MANIFEST 等文件，以便停服后整库还原。每个账号只保留最近一份。
    tmp = tempfile.NamedTemporaryFile(dir=profile, suffix=".tmp", delete=False)
    path = Path(tmp.name)
    try:
        with tmp:
            with zipfile.ZipFile(tmp, "w") as archive:
                for file in files:
                    archive.write(file, file.name)
            tmp.flush()
            os.fsync(tmp.fileno())
        path.replace(profile / LOCAL_STORAGE_BACKUP)
    finally:
        path.unlink(missing_ok=True)


def cleanup_local_storage(profile: Path):
    """沿用 main 的单文件阈值，只在浏览器离线且已备份整个数据库后移除超限文件。"""
    try:
        # 从备份还原时，可暂时停用该账号的大小检查，避免刚恢复的数据再次被移除。
        if (profile / "keep-local-storage").is_file():
            return
        default = _directory(profile, "Default")
        db = _directory(_directory(default, "Local Storage"), "leveldb")
        if not db.is_dir():
            return
        files = list(db.iterdir())
        if any(f.is_symlink() or not f.is_file() for f in files):
            logging.warning("Local Storage 包含非常规文件，已跳过清理：%s", db)
            return
        large = [f for f in files if f.suffix in (".ldb", ".log") and f.stat().st_size > LOCAL_STORAGE_LIMIT]
        if not large:
            return
        ensure_profile_idle(profile)
        _backup_leveldb(profile, files)
        logging.warning("将清理超过 5 MiB 的 Local Storage 文件，完整备份位于 %s", profile / LOCAL_STORAGE_BACKUP)
        for file in large:
            file.unlink()
            logging.info("已备份并清理超过 5 MiB 的 Local Storage 文件：%s", file)
    except (OSError, ValueError, RuntimeError, zipfile.LargeZipFile) as exc:
        logging.warning("浏览器存储清理未完成，保留未处理的文件：%s", exc)


def prepare_profile(profile: Path | str):
    """在每次实际启动 Chrome 前检查，重试启动时也可修复上次失败留下的文件。"""
    profile = Path(profile)
    ensure_profile_idle(profile)
    default = _directory(profile, "Default")
    default.mkdir(parents=True, exist_ok=True)
    for directory in (profile, default):
        for file in directory.iterdir():
            if file.name.endswith(".tmp") or file.name.startswith(".org.chromium.Chromium"):
                if file.is_file() or file.is_symlink():
                    try:
                        file.unlink(missing_ok=True)
                    except OSError as exc:
                        logging.warning("无法清理浏览器临时文件 %s：%s", file, exc)

    for file in (profile / "Local State", profile / "Default/Preferences"):
        _repair_json(file, required=True)
    for file in (default / "Secure Preferences", _directory(default, "Network") / "TransportSecurity"):
        _repair_json(file, required=False)
    for name in ("SingletonCookie", "SingletonLock", "SingletonSocket", "Default/LOCK"):
        (profile / name).unlink(missing_ok=True)
    cleanup_local_storage(profile)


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
