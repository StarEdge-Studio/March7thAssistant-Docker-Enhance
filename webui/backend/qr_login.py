"""扫码会话的启动、终止和身份确认。状态查询不产生任何写操作。"""

import logging
import re
import uuid

from webui.backend.account_manager import account_manager
from webui.backend.process_guard import jobs, run_child, runtime
from webui.backend.storage import account_path, read_json


def _result(status, message, **extra):
    return {"status": status, "message": message, "has_qr": False, **extra}


def confirm_identity(account_id, data):
    aid, uid = data["mihoyo_aid"], data["game_uid"]
    uids = set(data["all_uids"])
    if uid:
        uids.add(uid)
    name = account_manager.get_account(account_id)["name"]
    expected = re.search(r"\b(\d{9})\b", name)
    error = None
    if account_manager.find_duplicate_account(account_id, mihoyo_aid=aid) or any(
        account_manager.find_duplicate_account(account_id, game_uid=candidate) for candidate in uids
    ):
        error = "该通行证或游戏角色已绑定其他账号，请切换到正确的账号重试。"
    elif expected:
        if expected[1] in uids:
            uid = expected[1]
        elif uids or data["roles_api_ok"]:
            error = f"登录的角色与账号要求的 UID {expected[1]} 不符，请切换账号重试。"
        else:
            error = "未能确认游戏 UID，请重新扫码。"
    if error:
        account_manager.clear_profile_login_data(account_id)
        return _result("failed", error, purged=True)
    updates = {"is_logged_in": True, "mihoyo_aid": aid, "game_uid": uid}
    account_manager.update_account(account_id, **updates)
    return _result("success", "已确认登录并保存浏览器数据", already_logged_in=data["already_logged_in"], **updates)


class QrLogin:
    def __init__(self):
        self.results = {}
        self.session = None

    def start(self, account_id, reset):
        with jobs.lock:
            if not account_manager.get_account(account_id):
                raise LookupError("未找到该账号")
            session = uuid.uuid4().hex
            jobs.start("qr", [account_id], self._run, account_id, reset)
            self.session = session
            self.results.pop(account_id, None)
            return session

    @staticmethod
    def _paths(account_id):
        folder = account_path("runtime", account_id)
        return folder / "qr.json", folder / "qr.json.cancel", folder / "qr.png"

    def _run(self, account_id, reset):
        status, cancel, image = self._paths(account_id)
        result = _result("failed", "扫码登录进程意外退出，请重试。")
        try:
            for path in (status, cancel, image):
                path.unlink(missing_ok=True)
            if jobs.cancel.is_set():
                return
            with runtime(account_id, reset=reset) as (_, env):
                args = ["webui/backend/qr_login_runner.py", env["MARCH7TH_USER_PROFILE_DIR"], status, image]
                rc = run_child(args, env, jobs.cancel, 480, cancel)
            data = read_json(status, {})
            if rc == 0 and data.get("status") == "verifying":
                result = confirm_identity(account_id, data)
            elif data.get("status") == "failed":
                result = _result("failed", data["message"])
        except Exception as exc:
            logging.exception("账号 %s 扫码失败", account_id)
            result = _result("failed", f"扫码失败，请重试。{exc}")
        finally:
            with jobs.lock:
                for path in (status, cancel, image):
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        logging.exception("无法清除临时扫码文件")
                if not jobs.cancel.is_set():
                    self.results[account_id] = {**result, "session": self.session}
                self.session = None

    def _active(self, account_id, session):
        return (
            jobs.kind == "qr"
            and account_id in jobs.accounts
            and self.session
            and (not session or session == self.session)
        )

    def stop(self, account_id, session):
        with jobs.lock:
            if self._active(account_id, session):
                jobs.cancel.set()
                worker = jobs.thread
            else:
                return
        worker.join(timeout=10)

    def status(self, account_id, session):
        with jobs.lock:
            last = self.results.get(account_id)
            if last and (not session or session == last["session"]):
                return last
            if not self._active(account_id, session):
                return _result("idle", "扫码已结束")
            status, _, image = self._paths(account_id)
            data = read_json(status, _result("starting", "正在启动浏览器..."))
            # 等待进程退出、登录数据落盘和父进程校验，再对外发布最终状态。
            if data["status"] in ("verifying", "failed"):
                return _result("checking", "正在结束浏览器并确认登录结果...")
            if data["status"] == "waiting_scan" and image.is_file():
                data.update(has_qr=True, qr_mtime=image.stat().st_mtime)
            return data

    def image(self, account_id, session):
        with jobs.lock:
            if self._active(account_id, session):
                try:
                    return self._paths(account_id)[2].read_bytes()
                except FileNotFoundError:
                    pass
        return None


qr_login = QrLogin()
