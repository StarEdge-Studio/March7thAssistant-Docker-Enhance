"""账号 YAML 与上游独立数据目录之间的边界。"""

import hashlib
import io
from copy import deepcopy
from functools import lru_cache
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from utils.paths import CONFIG
from webui.backend.storage import ROOT, account_path, atomic_write

DOCKER_DEFAULT_OVERRIDES = {
    "cloud_game_enable": True,
    "browser_persistent_enable": True,
    "browser_headless_enable": True,
    "browser_headless_restart_on_not_logged_in": False,
    "after_finish": "Exit",
    "auto_update": False,
    "check_prerelease_enable": False,
}

# 仅覆盖子进程。本地客户端、循环等待与外部 Cookie 文件不应干扰 WebUI 队列。
RUNTIME_OVERRIDES = {
    **DOCKER_DEFAULT_OVERRIDES,
    "control_backend": "cloud",
    "no_run_immediately": False,
    "browser_dump_cookies_enable": False,
}


class ConfigConflict(ValueError):
    pass


def _create_yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    return y


def _to_plain_data(obj: Any) -> Any:
    """将 ruamel.yaml 的 CommentedMap/CommentedSeq 递归转换为标准 Python dict/list。"""
    if isinstance(obj, dict):
        return {str(k): _to_plain_data(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_plain_data(item) for item in obj]
    return obj


def _dump_yaml_str(data: Any) -> str:
    y = _create_yaml()
    buf = io.StringIO()
    y.dump(data, buf)
    return buf.getvalue()


@lru_cache(maxsize=1)
def _template():
    base = (ROOT / "assets/config/config.example.yaml").read_text(encoding="utf-8")
    extra = (ROOT / "webui/config.webui.example.yaml").read_text(encoding="utf-8")
    template = _create_yaml().load(base.rstrip() + "\n\n" + extra)
    template.update(DOCKER_DEFAULT_OVERRIDES)
    return template


def parse(text):
    try:
        data = _create_yaml().load(text)
    except YAMLError as exc:
        raise ValueError(f"YAML 语法错误，请检查配置：{exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("YAML 根节点必须是键值对映射")
    return data


def _fill_defaults(data, defaults):
    for key, value in defaults.items():
        if key not in data:
            data[key] = deepcopy(value)
            if key in defaults.ca.items:
                data.ca.items[key] = deepcopy(defaults.ca.items[key])
        elif isinstance(value, dict) and isinstance(data[key], dict):
            _fill_defaults(data[key], value)
    return data


def _update(data, patch):
    for key, value in patch.items():
        if key not in data:
            continue
        if isinstance(data[key], dict) and isinstance(value, dict):
            _update(data[key], value)
        else:
            data[key] = deepcopy(value)


def _revision(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _merge_changes(current, before, after):
    """三方比较。运行中用户改过的值优先，列表（如体力计划）作为整体处理。"""
    for key in before.keys() & after.keys() & current.keys():
        old, new = before[key], after[key]
        if old == new:
            continue
        if all(isinstance(x, dict) for x in (current[key], old, new)):
            _merge_changes(current[key], old, new)
        elif current[key] == old:
            current[key] = new


class AccountConfig:
    def __init__(self, account_id: str):
        self.path = account_path("configs", account_id, ".yaml")
        self.root = account_path("runtime", account_id)
        self.runtime = self.root / CONFIG
        self.snapshot = self.root / "before.yaml"

    def _source(self, revision=None):
        if not self.path.exists():
            if revision:
                raise ConfigConflict("配置文件已发生变化，请重新加载")
            self.reset()
        text = self.path.read_text(encoding="utf-8")
        version = _revision(text)
        if revision and revision != version:
            raise ConfigConflict("配置已被任务或其他页面更新，请重新加载后再保存")
        return text, version

    def _load(self, revision=None):
        text, _ = self._source(revision)
        return _fill_defaults(parse(text), _template())

    def read(self, editor=False):
        text, version = self._source()
        try:
            data = _fill_defaults(parse(text), _template())
        except ValueError as exc:
            if not editor:
                raise
            return {"config": None, "raw_yaml": text, "revision": version, "parse_error": str(exc)}
        return {"config": _to_plain_data(data), "raw_yaml": _dump_yaml_str(data), "revision": version}

    def _save(self, data):
        text = _dump_yaml_str(data)
        atomic_write(self.path, text)
        return {"config": _to_plain_data(data), "raw_yaml": text, "revision": _revision(text)}

    def save(self, patch, revision=None):
        data = self._load(revision)
        _update(data, patch)
        return self._save(data)

    def save_raw(self, text, revision=None):
        if revision:
            self._source(revision)
        return self._save(_fill_defaults(parse(text), _template()))

    def reset(self, revision=None):
        if revision:
            self._source(revision)
        return self._save(deepcopy(_template()))

    def prepare(self):
        # 上次容器可能在写回前被终止。保留损坏的快照，避免用新任务覆盖。
        self.sync()
        data = self._load()
        data.update(RUNTIME_OVERRIDES)
        args = data.get("browser_launch_argument", [])
        if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
            raise ValueError("浏览器启动参数必须是字符串列表")
        reserved = ("user-data-dir", "profile-directory", "remote-debugging-port")
        data["browser_launch_argument"] = [
            arg for arg in args if arg.strip().lstrip("-").partition("=")[0] not in reserved
        ]
        text = _dump_yaml_str(data)
        atomic_write(self.runtime, text)
        atomic_write(self.snapshot, text)
        return self.root

    def sync(self):
        if not self.snapshot.exists():
            return
        original = self.snapshot.read_text(encoding="utf-8")
        result = self.runtime.read_text(encoding="utf-8")
        if original != result:
            self._sync_changes(parse(original), parse(result))
        self.snapshot.unlink()
        self.runtime.unlink(missing_ok=True)

    def _sync_changes(self, before, after):
        for key in (*RUNTIME_OVERRIDES, "browser_launch_argument"):
            before.pop(key, None)
        if any(before[k] != after[k] for k in before.keys() & after.keys()):
            current = self._load()
            _merge_changes(current, before, after)
            self._save(current)
