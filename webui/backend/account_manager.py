"""服务进程内共享的账号与邀请记录，读取操作不探测或改写浏览器目录。"""

import datetime
import logging
import re
import secrets
import shutil
import threading
import time
import uuid
from copy import deepcopy
from typing import Any

from webui.backend.configs import AccountConfig
from webui.backend.profiles import extract_profile_identity
from webui.backend.storage import DATA_DIR, account_path, read_json, write_json

ACCOUNTS_FILE = DATA_DIR / "accounts.json"
INVITES_FILE = DATA_DIR / "invites.json"
INVITE_TTL_SECONDS = 7 * 86400


class AccountManager:
    def __init__(self):
        self._lock = threading.RLock()
        self.accounts = read_json(ACCOUNTS_FILE, [])
        self.invites = read_json(INVITES_FILE, [])
        seen = set()
        changed = False
        for i, acc in enumerate(self.accounts):
            aid = acc["id"]
            profile = account_path("profiles", aid)
            if aid in seen:
                raise ValueError(f"accounts.json 存在重复的账号 ID：{aid}")
            seen.add(aid)
            if not acc.get("secret_key"):
                acc["secret_key"] = uuid.uuid4().hex
                changed = True
            for key, default in {
                "username": "",
                "enabled": True,
                "order": i,
                "last_run_at": None,
                "last_run_status": None,
                "mihoyo_aid": "",
                "game_uid": "",
            }.items():
                if key not in acc or acc[key] is None and default is not None:
                    acc[key] = default
                    changed = True
            if acc.get("is_logged_in", True) and not (acc["mihoyo_aid"] and acc["game_uid"]):
                for key, value in extract_profile_identity(str(profile)).items():
                    if value and not acc[key]:
                        acc[key] = value
                        changed = True
            if "is_logged_in" not in acc:
                acc["is_logged_in"] = bool(acc["mihoyo_aid"] or acc["game_uid"])
                changed = True
            try:
                AccountConfig(aid).sync()
            except Exception:
                logging.exception("账号 %s 上次任务的配置未能写回，已保留运行文件", aid)
        self.accounts.sort(key=lambda a: a["order"])
        if changed:
            self._save_accounts_unlocked()

    def _save_accounts_unlocked(self):
        try:
            write_json(ACCOUNTS_FILE, self.accounts)
        except OSError:
            self.accounts = read_json(ACCOUNTS_FILE, [])
            raise

    def _save_invites_unlocked(self):
        try:
            write_json(INVITES_FILE, self.invites)
        except OSError:
            self.invites = read_json(INVITES_FILE, [])
            raise

    @staticmethod
    def _fmt_ts(ts: int | None) -> str:
        if not ts:
            return ""
        try:
            return datetime.datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M")
        except Exception:
            return ""

    def _format_invite_unlocked(self, inv: dict[str, Any]) -> dict[str, Any]:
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

    def create_invite(self, account_id: str) -> dict[str, Any] | None:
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

    def list_invites(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._format_invite_unlocked(inv) for inv in self.invites]

    def get_invite(self, code: str) -> dict[str, Any] | None:
        if not code:
            return None
        with self._lock:
            inv = next((i for i in self.invites if i.get("code") == code), None)
            if not inv:
                return None
            return self._format_invite_unlocked(inv)

    def refresh_invite(self, code: str) -> dict[str, Any] | None:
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

    def claim_invite(self, code: str, username: str = "") -> dict[str, Any]:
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

    def get_profile_dir(self, account_id: str):
        return account_path("profiles", account_id)

    def clear_profile_login_data(self, account_id: str):
        with self._lock:
            profile = self.get_profile_dir(account_id)
            if profile.exists():
                shutil.rmtree(profile)
            self.update_account(account_id, is_logged_in=False, mihoyo_aid="", game_uid="")

    def find_duplicate_account(
        self,
        exclude_account_id: str,
        mihoyo_aid: str | None = None,
        game_uid: str | None = None,
    ) -> dict[str, Any] | None:
        """查找是否已有其它账号卡片绑定了相同的米哈游通行证 AID 或游戏 UID。"""
        clean_aid = (mihoyo_aid or "").strip()
        clean_uid = (game_uid or "").strip()
        if not clean_aid and not clean_uid:
            return None

        with self._lock:
            for acc in self.accounts:
                if acc["id"] == exclude_account_id:
                    continue
                other_aid = (acc.get("mihoyo_aid") or "").strip()
                other_uid = (acc.get("game_uid") or "").strip()
                other_name = (acc.get("name") or "").strip()

                if clean_aid and other_aid and clean_aid == other_aid:
                    return deepcopy(acc)
                if clean_uid and (
                    (other_uid and clean_uid == other_uid)
                    or (re.fullmatch(r"\d{9}", other_name) and clean_uid == other_name)
                ):
                    return deepcopy(acc)

        return None

    def get_accounts(self):
        with self._lock:
            return deepcopy(sorted(self.accounts, key=lambda a: a["order"]))

    def get_account(self, account_id):
        with self._lock:
            return next((deepcopy(a) for a in self.accounts if a["id"] == account_id), None)

    def get_accounts_by_username(self, username):
        target = username.strip().lower()
        return [a for a in self.get_accounts() if target and a["username"].strip().lower() == target]

    def get_account_by_secret_key(self, secret_key: str) -> dict[str, Any] | None:
        """根据 Token 模式的 secret_key 查找对应账号。"""
        if not secret_key:
            return None
        key = secret_key.strip()
        with self._lock:
            for acc in self.accounts:
                if acc.get("secret_key") == key:
                    return deepcopy(acc)
            return None

    def add_account(self, name: str, username: str = "") -> dict[str, Any]:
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
            AccountConfig(account_id).reset()
            self.accounts.append(new_acc)
            self._save_accounts_unlocked()
            return deepcopy(new_acc)

    def update_account(self, account_id: str, **kwargs) -> dict[str, Any] | None:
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

    def regenerate_secret_key(self, account_id: str) -> str | None:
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

            config = AccountConfig(account_id)
            for directory in (self.get_profile_dir(account_id), config.root):
                if directory.exists():
                    shutil.rmtree(directory)
            config.path.unlink(missing_ok=True)
            account_path("runtime", account_id, "_runtime.yaml").unlink(missing_ok=True)
            return True

    def reorder_accounts(self, account_ids: list[str]) -> bool:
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

    def _config(self, account_id):
        if not any(a["id"] == account_id for a in self.accounts):
            raise ValueError("未找到该账号")
        return AccountConfig(account_id)

    def get_account_config(self, account_id, editor=False):
        with self._lock:
            return self._config(account_id).read(editor)

    def save_account_config_dict(self, account_id, new_config, revision=None):
        with self._lock:
            return self._config(account_id).save(new_config, revision)

    def save_account_config_raw(self, account_id, raw_yaml, revision=None):
        with self._lock:
            return self._config(account_id).save_raw(raw_yaml, revision)

    def reset_account_config(self, account_id, revision=None):
        with self._lock:
            return self._config(account_id).reset(revision)

    def prepare_runtime_config(self, account_id):
        with self._lock:
            return self._config(account_id).prepare()

    def sync_runtime_state_back(self, account_id):
        with self._lock:
            self._config(account_id).sync()


account_manager = AccountManager()
