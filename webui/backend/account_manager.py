import datetime
import io
import json
import os
import re
import secrets
import shutil
import threading
import time
import uuid
from copy import deepcopy
from typing import Any, Dict, List, Optional
from ruamel.yaml import YAML

DATA_DIR = os.path.abspath(os.environ.get("WEBUI_DATA_DIR", "webui/data"))
ACCOUNTS_FILE = os.path.join(DATA_DIR, "accounts.json")
INVITES_FILE = os.path.join(DATA_DIR, "invites.json")
PROFILES_DIR = os.path.join(DATA_DIR, "profiles")
CONFIGS_DIR = os.path.join(DATA_DIR, "configs")
RUNTIME_DIR = os.path.join(DATA_DIR, "runtime")
INVITE_TTL_SECONDS = 7 * 86400  # 固定 7 天有效期
EXAMPLE_CONFIG_PATH = os.path.abspath("assets/config/config.example.yaml")
WEBUI_EXAMPLE_CONFIG_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "../config.webui.example.yaml")
)

DOCKER_DEFAULT_OVERRIDES = {
    "cloud_game_enable": True,
    "browser_persistent_enable": True,
    "browser_headless_enable": True,
    "browser_headless_restart_on_not_logged_in": False,
    "after_finish": "Exit",
    "auto_update": False,
    "check_prerelease_enable": False,
}

# 禁止写回用户配置的容器运行期固定键
PROTECTED_RUNTIME_KEYS = {
    "cloud_game_enable",
    "browser_persistent_enable",
    "browser_headless_enable",
    "browser_headless_restart_on_not_logged_in",
    "after_finish",
    "auto_update",
}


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


def _write_yaml_atomic(file_path: str, data: Any) -> None:
    y = _create_yaml()
    tmp_path = file_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        y.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, file_path)


def _deep_merge_ruamel(target: Any, source: Dict[str, Any]) -> Any:
    """将 source 字典递归合并到 ruamel CommentedMap 中，保留原有的注释结构。"""
    if not isinstance(source, dict) or not isinstance(target, dict):
        return deepcopy(source)
    for k, v in source.items():
        if k in target and isinstance(target[k], dict) and isinstance(v, dict):
            _deep_merge_ruamel(target[k], v)
        else:
            target[k] = deepcopy(v)
    return target


def _merge_values_into_template(target: Any, source: Dict[str, Any]) -> Any:
    """
    仅将 source 中存在于最新模板 target 的配置值写入 target：
    保留最新空配置模板（config.example.yaml + config.webui.example.yaml）的完整注释、分组结构与新增字段，
    并自动剔除上游已删除的废弃旧键。
    """
    if not isinstance(source, dict) or not isinstance(target, dict):
        return target
    for k, v in source.items():
        if k not in target:
            continue
        if isinstance(target[k], dict) and isinstance(v, dict):
            _merge_values_into_template(target[k], v)
        else:
            target[k] = deepcopy(v)
    return target


class AccountManager:
    def __init__(self):
        self._lock = threading.RLock()
        self._ensure_dirs()
        self.accounts: List[Dict[str, Any]] = self._load_accounts()
        self.invites: List[Dict[str, Any]] = self._load_invites()
        self._ensure_all_account_files()

    def _ensure_dirs(self) -> None:
        for d in (DATA_DIR, PROFILES_DIR, CONFIGS_DIR, RUNTIME_DIR):
            os.makedirs(d, exist_ok=True)
        if not os.path.exists(ACCOUNTS_FILE):
            with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=2)
        if not os.path.exists(INVITES_FILE):
            with open(INVITES_FILE, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=2)

    def _load_accounts(self) -> List[Dict[str, Any]]:
        try:
            with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                return []
            changed = False
            for idx, acc in enumerate(data):
                if "secret_key" not in acc or not acc["secret_key"]:
                    acc["secret_key"] = uuid.uuid4().hex
                    changed = True
                if "username" not in acc or acc["username"] is None:
                    acc["username"] = ""
                    changed = True
                if "enabled" not in acc:
                    acc["enabled"] = True
                    changed = True
                if "order" not in acc:
                    acc["order"] = idx
                    changed = True
                if "is_logged_in" not in acc:
                    acc["is_logged_in"] = False
                    changed = True
                if "last_run_at" not in acc:
                    acc["last_run_at"] = None
                if "last_run_status" not in acc:
                    acc["last_run_status"] = None
                if "mihoyo_aid" not in acc or acc["mihoyo_aid"] is None:
                    acc["mihoyo_aid"] = ""
                    changed = True
                if "game_uid" not in acc or acc["game_uid"] is None:
                    acc["game_uid"] = ""
                    changed = True
                if (acc.get("is_logged_in") or self.check_profile_logged_in(acc["id"])) and (
                    not acc.get("mihoyo_aid") or not acc.get("game_uid")
                ):
                    ident = self.extract_profile_identity(acc["id"])
                    if ident.get("mihoyo_aid") and not acc.get("mihoyo_aid"):
                        acc["mihoyo_aid"] = ident["mihoyo_aid"]
                        changed = True
                    if ident.get("game_uid") and not acc.get("game_uid"):
                        acc["game_uid"] = ident["game_uid"]
                        changed = True
            data.sort(key=lambda x: x.get("order", 0))
            if changed:
                self._save_accounts_unlocked(data)
            return data
        except Exception:
            return []

    def _save_accounts_unlocked(self, accounts_list: Optional[List[Dict[str, Any]]] = None) -> None:
        target = accounts_list if accounts_list is not None else self.accounts
        tmp_file = ACCOUNTS_FILE + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(target, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_file, ACCOUNTS_FILE)

    def save_accounts(self) -> None:
        with self._lock:
            self._save_accounts_unlocked()

    def _load_invites(self) -> List[Dict[str, Any]]:
        try:
            with open(INVITES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                return []
            return data
        except Exception:
            return []

    def _save_invites_unlocked(self, invites_list: Optional[List[Dict[str, Any]]] = None) -> None:
        target = invites_list if invites_list is not None else self.invites
        tmp_file = INVITES_FILE + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(target, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_file, INVITES_FILE)

    @staticmethod
    def _fmt_ts(ts: Optional[int]) -> str:
        if not ts:
            return ""
        try:
            return datetime.datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M")
        except Exception:
            return ""

    def _format_invite_unlocked(self, inv: Dict[str, Any]) -> Dict[str, Any]:
        acc_id = inv.get("account_id", "")
        acc = next((a for a in self.accounts if a["id"] == acc_id), None)
        now = int(time.time())
        expires_at = int(inv.get("expires_at") or 0)
        used = bool(inv.get("used", False))

        if acc is None:
            status = "invalid"
        elif used:
            status = "used"
        elif now > expires_at:
            status = "expired"
        else:
            status = "active"

        return {
            "code": inv.get("code", ""),
            "account_id": acc_id,
            "account_name": acc["name"] if acc else (inv.get("account_name") or "已删除账号"),
            "created_at": int(inv.get("created_at") or 0),
            "created_at_str": self._fmt_ts(inv.get("created_at")),
            "expires_at": expires_at,
            "expires_at_str": self._fmt_ts(expires_at),
            "used": used,
            "used_by": inv.get("used_by") or "",
            "used_at": inv.get("used_at") or "",
            "status": status,
        }

    def create_invite(self, account_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            acc = next((a for a in self.accounts if a["id"] == account_id), None)
            if not acc:
                return None
            now = int(time.time())
            code = secrets.token_urlsafe(16)
            new_inv = {
                "code": code,
                "account_id": account_id,
                "account_name": acc["name"],
                "created_at": now,
                "expires_at": now + INVITE_TTL_SECONDS,
                "used": False,
                "used_by": "",
                "used_at": "",
            }
            self.invites.insert(0, new_inv)
            self._save_invites_unlocked()
            return self._format_invite_unlocked(new_inv)

    def list_invites(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [self._format_invite_unlocked(inv) for inv in self.invites]

    def get_invite(self, code: str) -> Optional[Dict[str, Any]]:
        if not code:
            return None
        with self._lock:
            inv = next((i for i in self.invites if i.get("code") == code), None)
            if not inv:
                return None
            return self._format_invite_unlocked(inv)

    def refresh_invite(self, code: str) -> Optional[Dict[str, Any]]:
        if not code:
            return None
        with self._lock:
            inv = next((i for i in self.invites if i.get("code") == code), None)
            if not inv:
                return None
            now = int(time.time())
            new_code = secrets.token_urlsafe(16)
            inv["code"] = new_code
            inv["created_at"] = now
            inv["expires_at"] = now + INVITE_TTL_SECONDS
            inv["used"] = False
            inv["used_by"] = ""
            inv["used_at"] = ""
            self._save_invites_unlocked()
            return self._format_invite_unlocked(inv)

    def delete_invite(self, code: str) -> bool:
        if not code:
            return False
        with self._lock:
            idx = next((i for i, inv in enumerate(self.invites) if inv.get("code") == code), None)
            if idx is None:
                return False
            self.invites.pop(idx)
            self._save_invites_unlocked()
            return True

    def claim_invite(self, code: str, username: str = "") -> Dict[str, Any]:
        with self._lock:
            inv = next((i for i in self.invites if i.get("code") == code), None)
            if not inv:
                raise ValueError("邀请链接不存在或已被删除")
            acc = next((a for a in self.accounts if a["id"] == inv.get("account_id")), None)
            if not acc:
                raise ValueError("该邀请链接关联的游戏账号已被删除")
            now = int(time.time())
            if now > int(inv.get("expires_at") or 0):
                raise ValueError("该邀请链接已过期，请联系管理员重新生成邀请链接")
            clean_user = (username or "").strip()
            if inv.get("used"):
                # 若同一用户在有效期内重复触发绑定（例如返回继续扫码），允许幂等通过
                existing_user = (inv.get("used_by") or "").strip().lower()
                if clean_user and existing_user == clean_user.lower():
                    return {
                        "invite": self._format_invite_unlocked(inv),
                        "account": deepcopy(acc),
                    }
                raise ValueError("该邀请链接已被使用")

            if clean_user:
                acc["username"] = clean_user
                inv["used_by"] = clean_user
            else:
                inv["used_by"] = "Token 密钥"

            inv["used"] = True
            inv["used_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            self._save_accounts_unlocked()
            self._save_invites_unlocked()
            return {
                "invite": self._format_invite_unlocked(inv),
                "account": deepcopy(acc),
            }

    def get_profile_dir(self, account_id: str) -> str:
        return os.path.abspath(os.path.join(PROFILES_DIR, account_id))

    def get_config_file_path(self, account_id: str) -> str:
        return os.path.abspath(os.path.join(CONFIGS_DIR, f"{account_id}.yaml"))

    def get_runtime_config_path(self, account_id: str) -> str:
        return os.path.abspath(os.path.join(RUNTIME_DIR, f"{account_id}_runtime.yaml"))

    def _init_profile_dir(self, account_id: str) -> None:
        """初始化账号的浏览器 Profile 目录及合法的 JSON 模板文件，防止首次启动报错。"""
        profile_dir = self.get_profile_dir(account_id)
        default_dir = os.path.join(profile_dir, "Default")
        os.makedirs(default_dir, exist_ok=True)
        for json_path in (
            os.path.join(profile_dir, "Local State"),
            os.path.join(default_dir, "Preferences"),
        ):
            if not os.path.exists(json_path) or os.path.getsize(json_path) == 0:
                try:
                    with open(json_path, "w", encoding="utf-8") as f:
                        f.write("{}")
                except Exception:
                    pass

    def _load_example_commented_map(self) -> Any:
        y = _create_yaml()
        combined_text = ""
        if os.path.exists(EXAMPLE_CONFIG_PATH):
            with open(EXAMPLE_CONFIG_PATH, "r", encoding="utf-8") as f:
                combined_text = f.read()
        if os.path.exists(WEBUI_EXAMPLE_CONFIG_PATH):
            with open(WEBUI_EXAMPLE_CONFIG_PATH, "r", encoding="utf-8") as f:
                webui_extra = f.read()
            if webui_extra.strip():
                combined_text = (combined_text.rstrip() + "\n\n" + webui_extra.lstrip()) if combined_text else webui_extra
        if combined_text:
            data = y.load(combined_text)
            if isinstance(data, dict):
                _deep_merge_ruamel(data, DOCKER_DEFAULT_OVERRIDES)
                return data
        return deepcopy(DOCKER_DEFAULT_OVERRIDES)

    def _ensure_account_config_file(self, account_id: str) -> None:
        cfg_path = self.get_config_file_path(account_id)
        base_map = self._load_example_commented_map()
        if not os.path.exists(cfg_path) or os.path.getsize(cfg_path) == 0:
            _write_yaml_atomic(cfg_path, base_map)
            return

        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                old_text = f.read()
        except OSError:
            return

        y = _create_yaml()
        try:
            user_data = y.load(old_text)
        except Exception:
            # 用户手动编辑存在 YAML 语法错误时保留原文件，不在启动阶段强行覆盖
            return

        if not isinstance(user_data, dict):
            return

        _merge_values_into_template(base_map, _to_plain_data(user_data))
        new_text = _dump_yaml_str(base_map)
        if new_text != old_text:
            tmp_path = cfg_path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8", newline="") as f:
                f.write(new_text)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, cfg_path)

    def _ensure_all_account_files(self) -> None:
        with self._lock:
            for acc in self.accounts:
                acc_id = acc["id"]
                self._init_profile_dir(acc_id)
                self._ensure_account_config_file(acc_id)

    def check_profile_logged_in(self, account_id: str) -> bool:
        """检查 Profile 目录中是否存在有效登录痕迹。"""
        profile_dir = self.get_profile_dir(account_id)
        if not os.path.exists(profile_dir):
            return False

        cookie_paths = [
            os.path.join(profile_dir, "Default", "Cookies"),
            os.path.join(profile_dir, "Default", "Network", "Cookies"),
        ]
        for cp in cookie_paths:
            try:
                if os.path.exists(cp) and os.path.getsize(cp) > 4096:
                    return True
            except OSError:
                pass

        leveldb_dir = os.path.join(profile_dir, "Default", "Local Storage", "leveldb")
        if os.path.exists(leveldb_dir):
            try:
                for fn in os.listdir(leveldb_dir):
                    if fn.endswith((".ldb", ".log")):
                        fp = os.path.join(leveldb_dir, fn)
                        if os.path.isfile(fp) and os.path.getsize(fp) > 512:
                            return True
            except OSError:
                pass
        return False

    def extract_profile_identity(self, account_id: str) -> Dict[str, str]:
        """从浏览器 Profile 的 Local Storage (LevelDB) 中提取已登录的米哈游通行证 AID 与游戏 UID。"""
        result = {"mihoyo_aid": "", "game_uid": ""}
        profile_dir = self.get_profile_dir(account_id)
        leveldb_dir = os.path.join(profile_dir, "Default", "Local Storage", "leveldb")
        if not os.path.exists(leveldb_dir):
            return result

        aid_patterns = [
            re.compile(rb'"accountId"\s*:\s*"([1-9]\d{4,12})"'),
            re.compile(rb'PAYMENT_ABTEST([1-9]\d{4,12})'),
            re.compile(rb'"app_login_session"\s*:\s*"[0-9a-fA-F-]+_([1-9]\d{4,12})_\d+"'),
            re.compile(rb'"aid"\s*:\s*"([1-9]\d{4,12})"'),
        ]
        uid_patterns = [
            re.compile(rb'"role_id"\s*:\s*"(\d{9})"'),
            re.compile(rb'"game_uid"\s*:\s*"(\d{9})"'),
        ]

        try:
            files = [
                os.path.join(leveldb_dir, fn)
                for fn in os.listdir(leveldb_dir)
                if fn.endswith((".ldb", ".log"))
            ]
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

    def clear_profile_login_data(self, account_id: str) -> None:
        """清理指定账号 Profile 中的登录凭证与缓存数据（用于阻断错绑/重绑账号）。"""
        profile_dir = self.get_profile_dir(account_id)
        default_dir = os.path.join(profile_dir, "Default")
        if os.path.exists(default_dir):
            for rel_target in (
                "Cookies",
                "Cookies-journal",
                os.path.join("Network", "Cookies"),
                os.path.join("Network", "Cookies-journal"),
                "Local Storage",
                "Session Storage",
                "IndexedDB",
            ):
                target_path = os.path.join(default_dir, rel_target)
                try:
                    if os.path.isdir(target_path):
                        shutil.rmtree(target_path, ignore_errors=True)
                    elif os.path.exists(target_path):
                        os.remove(target_path)
                except OSError:
                    pass
        self._init_profile_dir(account_id)
        self.update_account(account_id, is_logged_in=False, mihoyo_aid="", game_uid="")

    def find_duplicate_account(
        self,
        exclude_account_id: str,
        mihoyo_aid: Optional[str] = None,
        game_uid: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """查找是否已有其它账号卡片绑定了相同的米哈游通行证 AID 或游戏 UID。"""
        clean_aid = (mihoyo_aid or "").strip()
        clean_uid = (game_uid or "").strip()
        if not clean_aid and not clean_uid:
            return None

        with self._lock:
            changed = False
            for acc in self.accounts:
                if acc["id"] == exclude_account_id:
                    continue
                if (acc.get("is_logged_in") or self.check_profile_logged_in(acc["id"])) and (
                    not acc.get("mihoyo_aid") or not acc.get("game_uid")
                ):
                    ident = self.extract_profile_identity(acc["id"])
                    if ident.get("mihoyo_aid") and not acc.get("mihoyo_aid"):
                        acc["mihoyo_aid"] = ident["mihoyo_aid"]
                        changed = True
                    if ident.get("game_uid") and not acc.get("game_uid"):
                        acc["game_uid"] = ident["game_uid"]
                        changed = True

                other_aid = (acc.get("mihoyo_aid") or "").strip()
                other_uid = (acc.get("game_uid") or "").strip()
                other_name = (acc.get("name") or "").strip()

                if clean_aid and other_aid and clean_aid == other_aid:
                    if changed:
                        self._save_accounts_unlocked()
                    return deepcopy(acc)
                if clean_uid and (
                    (other_uid and clean_uid == other_uid)
                    or (re.fullmatch(r"\d{9}", other_name) and clean_uid == other_name)
                ):
                    if changed:
                        self._save_accounts_unlocked()
                    return deepcopy(acc)

            if changed:
                self._save_accounts_unlocked()
        return None

    def _sync_account_login_and_identity_unlocked(self, acc: Dict[str, Any]) -> bool:
        changed = False
        if self.check_profile_logged_in(acc["id"]) and not acc.get("is_logged_in"):
            acc["is_logged_in"] = True
            changed = True
        if acc.get("is_logged_in") and (not acc.get("mihoyo_aid") or not acc.get("game_uid")):
            ident = self.extract_profile_identity(acc["id"])
            if ident.get("mihoyo_aid") and not acc.get("mihoyo_aid"):
                acc["mihoyo_aid"] = ident["mihoyo_aid"]
                changed = True
            if ident.get("game_uid") and not acc.get("game_uid"):
                acc["game_uid"] = ident["game_uid"]
                changed = True
        return changed

    def get_accounts(self) -> List[Dict[str, Any]]:
        with self._lock:
            changed = False
            for acc in self.accounts:
                if self._sync_account_login_and_identity_unlocked(acc):
                    changed = True
            if changed:
                self._save_accounts_unlocked()
            return [deepcopy(a) for a in sorted(self.accounts, key=lambda x: x.get("order", 0))]

    def get_account(self, account_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            for acc in self.accounts:
                if acc["id"] == account_id:
                    if self._sync_account_login_and_identity_unlocked(acc):
                        self._save_accounts_unlocked()
                    return deepcopy(acc)
            return None

    def get_accounts_by_username(self, username: str) -> List[Dict[str, Any]]:
        """根据 OIDC username 查找绑定的账号列表。"""
        if not username:
            return []
        target = username.strip().lower()
        if not target:
            return []
        with self._lock:
            matched = []
            changed = False
            for acc in sorted(self.accounts, key=lambda x: x.get("order", 0)):
                bound = (acc.get("username") or "").strip().lower()
                if bound and bound == target:
                    if self._sync_account_login_and_identity_unlocked(acc):
                        changed = True
                    matched.append(deepcopy(acc))
            if changed:
                self._save_accounts_unlocked()
            return matched

    def get_account_by_secret_key(self, secret_key: str) -> Optional[Dict[str, Any]]:
        """根据 Token 模式的 secret_key 查找对应账号。"""
        if not secret_key:
            return None
        key = secret_key.strip()
        with self._lock:
            for acc in self.accounts:
                if acc.get("secret_key") == key:
                    return deepcopy(acc)
            return None

    def add_account(self, name: str, username: str = "") -> Dict[str, Any]:
        with self._lock:
            account_id = f"acc_{uuid.uuid4().hex[:8]}"
            new_acc = {
                "id": account_id,
                "name": (name or "").strip() or "未命名账号",
                "username": (username or "").strip(),
                "secret_key": uuid.uuid4().hex,
                "enabled": True,
                "order": len(self.accounts),
                "is_logged_in": False,
                "mihoyo_aid": "",
                "game_uid": "",
                "last_run_at": None,
                "last_run_status": None,
            }
            self.accounts.append(new_acc)
            self._init_profile_dir(account_id)
            self._ensure_account_config_file(account_id)
            self._save_accounts_unlocked()
            return deepcopy(new_acc)

    def update_account(self, account_id: str, **kwargs) -> Optional[Dict[str, Any]]:
        allowed_fields = {
            "name",
            "username",
            "enabled",
            "order",
            "is_logged_in",
            "mihoyo_aid",
            "game_uid",
            "last_run_at",
            "last_run_status",
        }
        with self._lock:
            for acc in self.accounts:
                if acc["id"] == account_id:
                    for k, v in kwargs.items():
                        if k in allowed_fields and v is not None:
                            if k in ("name", "username", "mihoyo_aid", "game_uid") and isinstance(v, str):
                                acc[k] = v.strip()
                            else:
                                acc[k] = v
                    self._save_accounts_unlocked()
                    return deepcopy(acc)
            return None

    def regenerate_secret_key(self, account_id: str) -> Optional[str]:
        with self._lock:
            for acc in self.accounts:
                if acc["id"] == account_id:
                    acc["secret_key"] = uuid.uuid4().hex
                    self._save_accounts_unlocked()
                    return acc["secret_key"]
            return None

    def delete_account(self, account_id: str) -> bool:
        with self._lock:
            idx_to_remove = None
            for idx, acc in enumerate(self.accounts):
                if acc["id"] == account_id:
                    idx_to_remove = idx
                    break
            if idx_to_remove is None:
                return False

            self.accounts.pop(idx_to_remove)
            for idx, acc in enumerate(self.accounts):
                acc["order"] = idx
            self._save_accounts_unlocked()

            before_len = len(self.invites)
            self.invites = [inv for inv in self.invites if inv.get("account_id") != account_id]
            if len(self.invites) != before_len:
                self._save_invites_unlocked()

            profile_dir = self.get_profile_dir(account_id)
            if os.path.exists(profile_dir):
                shutil.rmtree(profile_dir, ignore_errors=True)

            for fpath in (self.get_config_file_path(account_id), self.get_runtime_config_path(account_id)):
                if os.path.exists(fpath):
                    try:
                        os.remove(fpath)
                    except OSError:
                        pass
            return True

    def reorder_accounts(self, account_ids: List[str]) -> bool:
        with self._lock:
            id_map = {acc["id"]: acc for acc in self.accounts}
            new_list = []
            for idx, aid in enumerate(account_ids):
                if aid in id_map:
                    acc = id_map.pop(aid)
                    acc["order"] = idx
                    new_list.append(acc)
            for acc in id_map.values():
                acc["order"] = len(new_list)
                new_list.append(acc)
            self.accounts = new_list
            self._save_accounts_unlocked()
            return True

    # ==================== 独立配置读写与合并 ====================

    def _load_merged_commented_config(self, account_id: str) -> Any:
        """
        加载最新空配置模板（config.example.yaml + config.webui.example.yaml）作为基底，
        仅把账号已有配置值写入该新模板，保留最新注释结构并剔除已废弃旧键。
        """
        self._ensure_account_config_file(account_id)
        base_map = self._load_example_commented_map()
        cfg_path = self.get_config_file_path(account_id)
        y = _create_yaml()
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                user_data = y.load(f)
            if isinstance(user_data, dict):
                _merge_values_into_template(base_map, _to_plain_data(user_data))
        except Exception:
            pass
        return base_map

    def get_account_config(self, account_id: str) -> Dict[str, Any]:
        """获取账号的完整合并配置（同时返回给简单模式用的 JSON dict 和给高级模式用的带注释 YAML 文本）。"""
        with self._lock:
            merged_map = self._load_merged_commented_config(account_id)
            raw_yaml = _dump_yaml_str(merged_map)
            plain_dict = _to_plain_data(merged_map)
            return {
                "config": plain_dict,
                "raw_yaml": raw_yaml,
            }

    def save_account_config_dict(self, account_id: str, new_config: Dict[str, Any]) -> Dict[str, Any]:
        """从简单模式保存账号配置，将其合并到最新带注释的空配置模板并持久化到账号独立 YAML。"""
        if not isinstance(new_config, dict):
            raise ValueError("配置必须是 JSON 对象")
        with self._lock:
            merged_map = self._load_merged_commented_config(account_id)
            _merge_values_into_template(merged_map, new_config)
            cfg_path = self.get_config_file_path(account_id)
            _write_yaml_atomic(cfg_path, merged_map)
            return self.get_account_config(account_id)

    def save_account_config_raw(self, account_id: str, raw_yaml: str) -> Dict[str, Any]:
        """从高级模式保存 YAML 文本，校验合法性后仅把有效配置值写入最新带注释的空配置模板。"""
        y = _create_yaml()
        try:
            parsed = y.load(raw_yaml)
        except Exception as e:
            raise ValueError(f"YAML 语法错误: {e}") from e

        if not isinstance(parsed, dict):
            raise ValueError("YAML 根节点必须是键值对映射 (Mapping)")

        with self._lock:
            # 始终以最新空配置模板作为输出骨架，保留最新注释与字段顺序，仅迁移有效配置值并剔除废弃键
            base_map = self._load_example_commented_map()
            _merge_values_into_template(base_map, _to_plain_data(parsed))
            cfg_path = self.get_config_file_path(account_id)
            _write_yaml_atomic(cfg_path, base_map)
            return self.get_account_config(account_id)

    def reset_account_config(self, account_id: str) -> Dict[str, Any]:
        """重置账号配置为默认配置。"""
        with self._lock:
            base_map = self._load_example_commented_map()
            cfg_path = self.get_config_file_path(account_id)
            _write_yaml_atomic(cfg_path, base_map)
            return self.get_account_config(account_id)

    def prepare_runtime_config(self, account_id: str) -> tuple[str, Dict[str, Any]]:
        """
        生成运行期配置文件（与 assets/config/config.example.yaml 合并，并注入 Docker 必需项）。
        返回 (runtime_config_path, before_snapshot_dict)。
        """
        with self._lock:
            self._init_profile_dir(account_id)
            merged_map = self._load_merged_commented_config(account_id)
            for k, v in DOCKER_DEFAULT_OVERRIDES.items():
                merged_map[k] = v
            runtime_path = self.get_runtime_config_path(account_id)
            _write_yaml_atomic(runtime_path, merged_map)
            return runtime_path, _to_plain_data(merged_map)

    def sync_runtime_state_back(
        self, account_id: str, before_snapshot: Dict[str, Any], runtime_config_path: str
    ) -> None:
        """
        将小助手运行期间自动更新的状态字段（如 *_timestamp、power_plan、already_used_codes 等）
        同步写回账号的独立配置文件。
        """
        if not os.path.exists(runtime_config_path):
            return
        y = _create_yaml()
        try:
            with open(runtime_config_path, "r", encoding="utf-8") as f:
                after_map = y.load(f)
            if not isinstance(after_map, dict):
                return
            after_plain = _to_plain_data(after_map)
        except Exception:
            return

        changed_fields: Dict[str, Any] = {}
        for k, after_val in after_plain.items():
            if k in PROTECTED_RUNTIME_KEYS:
                continue
            before_val = before_snapshot.get(k)
            if after_val != before_val:
                changed_fields[k] = after_val

        if changed_fields:
            with self._lock:
                merged_map = self._load_merged_commented_config(account_id)
                _merge_values_into_template(merged_map, changed_fields)
                cfg_path = self.get_config_file_path(account_id)
                _write_yaml_atomic(cfg_path, merged_map)


account_manager = AccountManager()
