"""任务队列和扫码共用一个运行槽。只有创建 Popen 的线程负责等待和回收。"""

import logging
import os
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

import psutil

from utils.paths import LOGS
from webui.backend.account_manager import account_manager
from webui.backend.profiles import cleanup_local_storage, ensure_profile_idle
from webui.backend.storage import ROOT, write_json


class JobSlot:
    def __init__(self):
        self.lock = threading.RLock()
        self.kind = None
        self.accounts = frozenset()
        self.thread = None
        self.cancel = threading.Event()
        self.closed = False

    def start(self, kind, ids, target, *args):
        with self.lock:
            if self.closed:
                raise RuntimeError("服务正在关闭")
            if self.kind:
                raise RuntimeError("已有扫码或运行任务，请等待结束后再试")
            self.kind = kind
            self.accounts = frozenset(ids)
            self.cancel.clear()

            def run():
                try:
                    target(*args)
                except Exception:
                    logging.exception("后台任务执行失败")
                finally:
                    with self.lock:
                        self._release()

            self.thread = threading.Thread(target=run, name=f"m7a-{kind}", daemon=True)
            try:
                self.thread.start()
            except Exception:
                self._release()
                raise

    def _release(self):
        self.kind = self.thread = None
        self.accounts = frozenset()

    def shutdown(self):
        with self.lock:
            self.closed = True
            self.cancel.set()
            worker = self.thread
        if worker:
            worker.join(timeout=15)
            if worker.is_alive():
                logging.error("后台任务未能在 15 秒内结束")


jobs = JobSlot()


@contextmanager
def runtime(account_id, log_level="follow", reset=False):
    profile = account_manager.get_profile_dir(account_id)
    ensure_profile_idle(profile)
    if reset:
        account_manager.clear_profile_login_data(account_id)
    root = account_manager.prepare_runtime_config(account_id)
    try:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("WEBUI_", "OIDC_"))}
        for key in ("M7A_SESSION_LAYOUT", "MARCH7TH_CONFIG_READONLY", "MARCH7TH_DESKTOP_TWIN"):
            env.pop(key, None)
        log_root = os.environ.get("WEBUI_LOG_DIR") or ROOT / LOGS
        env.update(
            M7A_DATA_DIR=str(root),
            M7A_LOG_DIR=os.path.abspath(os.path.join(log_root, account_id)),
            MARCH7TH_USER_PROFILE_DIR=str(profile),
            MARCH7TH_WEBUI_STARTED="true",
            MARCH7TH_DOCKER_STARTED="true",
            MARCH7TH_CLOUD_GAME_ENABLE="true",
            MARCH7TH_BROWSER_HEADLESS_ENABLE="true",
            MARCH7TH_BROWSER_HEADLESS_RESTART_ON_NOT_LOGGED_IN="false",
            MARCH7TH_AFTER_FINISH="Exit",
            MARCH7TH_NO_RUN_IMMEDIATELY="false",
            MARCH7TH_NON_INTERACTIVE="1",
            MARCH7TH_CONTROL_FILE=str(root / "control.json"),
            PYTHONIOENCODING="utf-8",
        )
        if log_level == "follow":
            env.pop("MARCH7TH_LOG_LEVEL", None)
        else:
            env["MARCH7TH_LOG_LEVEL"] = "INFO" if log_level == "info" else "DEBUG"
        yield root, env
    finally:
        account_manager.sync_runtime_state_back(account_id)
        # run_child 已等待任务退出并回收进程。浏览器仍占用目录时留待下次启动处理。
        cleanup_local_storage(profile)


def _signal_group(pid, sig):
    try:
        os.killpg(pid, sig)
        return True
    except ProcessLookupError:
        return False


def _cleanup(proc, descendants):
    # start_new_session 创建的组 ID 与子进程 PID 相同。即使主进程先退出，
    # 仍可关闭同组后代。tini 负责回收被重新托管的孤儿进程。
    if os.name == "posix" and _signal_group(proc.pid, signal.SIGTERM):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            proc.poll()
            if not _signal_group(proc.pid, 0):
                break
            time.sleep(0.1)
        else:
            _signal_group(proc.pid, signal.SIGKILL)
    for child in descendants:
        try:
            if child.is_running():
                child.terminate()
        except psutil.NoSuchProcess:
            continue
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=2)
    _, alive = psutil.wait_procs(descendants, timeout=1)
    for child in alive:
        try:
            child.kill()
        except psutil.NoSuchProcess:
            continue


def run_child(args, env, cancel, timeout, control, stdout=None):
    """先请求正常退出，超时才清理本次启动的进程。直接重定向文件，避免管道阻塞。"""
    if cancel.is_set():
        return None
    control.unlink(missing_ok=True)
    kwargs = (
        {"start_new_session": True}
        if os.name == "posix"
        else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    )
    proc = subprocess.Popen(
        [sys.executable, "-u", *args],
        cwd=ROOT,
        env=env,
        stdout=stdout,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        **kwargs,
    )
    descendants = set()
    deadline = time.monotonic() + timeout
    try:
        while proc.poll() is None:
            try:
                descendants.update(psutil.Process(proc.pid).children(recursive=True))
            except psutil.NoSuchProcess:
                break
            expired = time.monotonic() >= deadline
            if expired or cancel.is_set():
                write_json(control, {"command": "stop"})
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    logging.warning("子进程 %s 未响应停止请求，正在强制清理", proc.pid)
                if expired:
                    raise TimeoutError(f"超过 {timeout} 秒运行时限，已停止本次任务")
                return None
            cancel.wait(0.5)
        return proc.wait(timeout=2)
    finally:
        _cleanup(proc, descendants)
        control.unlink(missing_ok=True)
