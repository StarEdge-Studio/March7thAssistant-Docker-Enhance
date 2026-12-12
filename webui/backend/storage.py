"""WebUI 的持久化文件。所有元数据只由服务进程写入。"""

import json
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("WEBUI_DATA_DIR") or ROOT / "webui/data").resolve()
LOGS_DIR = DATA_DIR / "logs"


def account_path(folder: str, account_id: str, suffix: str = "") -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", account_id):
        raise ValueError("账号 ID 无效")
    directory = DATA_DIR / folder
    path = directory / (account_id + suffix)
    if path.resolve().parent != directory.resolve() or path.is_symlink():
        raise ValueError("账号目录必须独立")
    return path


def read_json(path: Path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except ValueError as exc:
        raise ValueError(f"{path.name} 无法解析，请检查文件或从备份还原") from exc
    if not isinstance(data, type(default)):
        raise ValueError(f"{path.name} 格式错误，请检查文件或从备份还原")
    return data


def atomic_write(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_json(path: Path, data):
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2))
