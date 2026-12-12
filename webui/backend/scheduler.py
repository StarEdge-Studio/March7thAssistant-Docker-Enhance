import codecs
import datetime
import logging
import os
import re
import threading
import urllib.request
from pathlib import Path
from typing import Any

from webui.backend.account_manager import account_manager
from webui.backend.process_guard import jobs, run_child, runtime
from webui.backend.storage import DATA_DIR, LOGS_DIR, read_json, write_json

SETTINGS_FILE = DATA_DIR / "settings.json"
HISTORY_FILE = DATA_DIR / "run_history.json"
VALID_UI_THEMES = {"default", "march7th", "evernight", "tenghuang", "firefly", "cyrene"}


def normalize_ui_theme(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if val == "hyacine":
        return "firefly"
    return val if val in VALID_UI_THEMES else "default"


ANSI_ESCAPE_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
GAME_UID_RE = re.compile(r"UID[:：]\s*(\d{9})")


def schedule_times(value):
    values = value if isinstance(value, list) else re.split(r"[,，\s]+", str(value).strip())
    if not values or any(not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", str(t)) for t in values):
        raise ValueError("每日触发时间请使用 24 小时制，例如 04:00,16:30")
    return sorted(set(values))


def validate_settings(settings):
    result = dict(settings)
    result["ui_theme"] = normalize_ui_theme(result.get("ui_theme"))
    result["daily_run_time"] = ",".join(schedule_times(result["daily_run_time"]))
    for key, minimum, maximum in (
        ("check_internet_Wait", 5, 3600),
        ("check_internet_MaxRetries", 1, 30),
        ("account_timeout_minutes", 1, 1440),
    ):
        try:
            value = int(str(result[key]))
        except (ValueError, TypeError) as exc:
            raise ValueError("等待时间、运行时限和重试次数必须填写整数") from exc
        if not minimum <= value <= maximum:
            raise ValueError(f"{key} 应在 {minimum} 至 {maximum} 之间")
        result[key] = value
    for key in ("daily_run_enabled", "check_internet", "allow_user_manual_run", "debug_mode"):
        if not isinstance(result[key], bool):
            raise ValueError(f"{key} 需要布尔值")
    if result["global_log_level"] not in ("follow", "debug", "verbose", "info"):
        raise ValueError("无效的全局日志级别")
    return result


def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Scheduler:
    def __init__(self):
        self._lock = jobs.lock
        self._shutdown = threading.Event()
        self._timer_thread = None
        self._last_scheduled = None
        self._pending_schedule = None
        self._skip = threading.Event()
        self.current = None
        self.internet_retry_info = None
        self.settings = self._load_settings()
        self.history = read_json(HISTORY_FILE, [])[:100]

    def start(self):
        with self._lock:
            jobs.closed = False
            self._shutdown.clear()
            self._cleanup_stale_running_states()
            self._timer_thread = threading.Thread(target=self._schedule_loop, name="m7a-scheduler", daemon=True)
            self._timer_thread.start()

    def shutdown(self):
        self._shutdown.set()
        with self._lock:
            jobs.cancel.set()
            self._skip.set()
        jobs.shutdown()
        if self._timer_thread:
            self._timer_thread.join(timeout=2)

    def _cleanup_stale_running_states(self):
        changed = False
        for item in self.history:
            if item.get("status") == "running":
                item.update(status="error", end_time=now_str())
                changed = True
                if item.get("log_file"):
                    try:
                        with (LOGS_DIR / Path(item["log_file"]).name).open("a", encoding="utf-8") as f:
                            f.write("\n[WebUI] 服务重启，上次运行未正常结束。\n")
                    except OSError:
                        logging.exception("无法写入上次运行中断记录")
        if changed:
            self._save_history_unlocked()
        for acc in account_manager.get_accounts():
            if acc.get("last_run_status") == "running":
                account_manager.update_account(acc["id"], last_run_status="error")

    def _load_settings(self) -> dict[str, Any]:
        default_settings = {
            "daily_run_enabled": False,
            "account_timeout_minutes": 240,
            "daily_run_time": "04:00",
            "check_internet": False,
            "check_internet_Wait": 60,
            "check_internet_MaxRetries": 3,
            "allow_user_manual_run": True,
            "debug_mode": False,
            "global_log_level": "follow",  # "follow" (跟随账号配置) | "info" (仅INFO) | "debug" (详细)
            "ui_theme": normalize_ui_theme(
                os.environ.get("WEBUI_THEME") or os.environ.get("WEBUI_FRONTEND") or os.environ.get("WEBUI_UI")
            ),
        }
        saved = read_json(SETTINGS_FILE, {})
        if not saved:
            write_json(SETTINGS_FILE, default_settings)
        try:
            return validate_settings({**default_settings, **saved})
        except ValueError:
            logging.exception("定时设置无效，已暂停定时运行，请重新保存设置")
            fallback = default_settings.copy()
            for key in default_settings.keys() & saved.keys():
                try:
                    fallback = validate_settings({**fallback, key: saved[key]})
                except ValueError:
                    logging.warning("配置项 %s 无效，暂时使用默认值", key)
            fallback["daily_run_enabled"] = False
            return fallback

    def update_settings(self, patch):
        with self._lock:
            updated = validate_settings(
                {**self.settings, **{k: v for k, v in patch.items() if k in self.settings}}
            )
            write_json(SETTINGS_FILE, updated)
            self.settings = updated
            return dict(updated)

    def _save_history_unlocked(self):
        self.history = self.history[:100]
        write_json(HISTORY_FILE, self.history)

    def get_history_for_context(self, role, account_ids):
        with self._lock:
            return [dict(h) for h in self.history if role == "admin" or h.get("account_id") in account_ids]

    def get_status(self, role, account_ids):
        with self._lock:
            current = self.current or {}
            visible = role == "admin" or current.get("account_id") in account_ids
            running = jobs.kind == "queue"
            return {
                "is_running": running,
                "latest_log_file": next(
                    (
                        h.get("log_file")
                        for h in self.history
                        if role == "admin" or h.get("account_id") in account_ids
                    ),
                    None,
                ),
                "qr_running": jobs.kind == "qr",
                **{
                    f"current_{key}": current.get(key) if visible else None
                    for key in ("account_id", "account_name", "run_id", "log_file", "task_id", "task_name")
                },
                "stop_requested": running and visible and (jobs.cancel.is_set() or self._skip.is_set()),
                "internet_retry_info": self.internet_retry_info if role == "admin" else None,
                "settings": dict(self.settings),
            }

    def start_run(self, account_id=None, allowed_account_ids=None, task_id=None, task_label=None):
        with self._lock:
            queue = [
                a
                for a in account_manager.get_accounts()
                if (a["id"] == account_id if account_id else a["enabled"])
                and (allowed_account_ids is None or a["id"] in allowed_account_ids)
            ]
            if not queue:
                return False, "没有可执行的账号，请先添加或启用账号"
            try:
                jobs.start(
                    "queue",
                    [a["id"] for a in queue],
                    self._execute_queue,
                    queue,
                    task_id,
                    task_label,
                    self.settings,
                    bool(account_id),
                )
            except RuntimeError as exc:
                return False, str(exc)
            return True, f"专项任务「{task_label}」已启动" if task_id else "任务队列已启动"

    def stop_run(self, allowed_ids=None, run_id=None):
        with self._lock:
            if jobs.kind != "queue":
                return False, "当前没有正在运行的任务"
            current = self.current or {}
            if run_id and current.get("run_id") != run_id:
                return False, "该任务已结束，请刷新运行状态"
            if allowed_ids is not None and current.get("account_id") not in allowed_ids:
                raise PermissionError("只能停止自己正在运行的账号")
            if allowed_ids is None or jobs.accounts.issubset(allowed_ids):
                jobs.cancel.set()
            self._skip.set()
            return True, "已请求停止，正在等待浏览器退出"

    def _check_internet_connectivity(self) -> bool:
        for url in ("https://www.mihoyo.com", "https://www.baidu.com", "https://www.qq.com"):
            if jobs.cancel.is_set():
                break
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    if resp.status == 200:
                        return True
            except Exception:
                continue
        return False

    def _online(self, settings):
        if not settings["check_internet"]:
            return True
        wait = settings["check_internet_Wait"]
        retries = settings["check_internet_MaxRetries"]
        for attempt in range(retries + 1):
            if self._check_internet_connectivity():
                return True
            if jobs.cancel.is_set():
                return False
            if attempt < retries:
                self.internet_retry_info = {"retry": attempt + 1, "max_retries": retries, "wait": wait}
                if jobs.cancel.wait(wait):
                    return False
        return False

    def _execute_queue(self, queue, task, label, settings, single):
        try:
            online = self._online(settings)
            self.internet_retry_info = None
            for acc in queue:
                if jobs.cancel.is_set():
                    break
                try:
                    latest = account_manager.get_account(acc["id"])
                    if latest and (single or latest["enabled"]):
                        self._run_single_account(latest, task, label, settings, online)
                except Exception:
                    logging.exception("账号 %s 运行记录保存失败，将继续下一个账号", acc["id"])
        finally:
            self.internet_retry_info = None
            self.current = None
            self._skip.clear()

    def _run_single_account(self, account, task, label, settings, online):
        aid, name = account["id"], account["name"]
        run_id = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f_") + aid
        record = {
            "run_id": run_id,
            "account_id": aid,
            "account_name": name,
            "task_id": task or "main",
            "task_name": label or "完整运行",
            "start_time": now_str(),
            "end_time": None,
            "status": "running",
            "log_file": f"{run_id}.log",
            "debug_mode": settings["debug_mode"],
        }
        log_path = LOGS_DIR / record["log_file"]
        status = "error"
        try:
            with self._lock:
                if jobs.cancel.is_set():
                    return
                self._skip.clear()
                self.current = record
                self.history.insert(0, record)
                self._save_history_unlocked()
            if not settings["debug_mode"]:
                account_manager.update_account(aid, last_run_at=record["start_time"], last_run_status="running")
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            with log_path.open("w", encoding="utf-8") as lf:
                lf.write(
                    f"========== 开始执行账号: {name} ({aid}) ==========\n"
                    f"执行任务: {record['task_name']} ({record['task_id']})\n启动时间: {record['start_time']}\n"
                )
                lf.flush()
                if not online:
                    raise ConnectionError("网络连通性检查重试后仍失败，已跳过本轮任务")
                if settings["debug_mode"]:
                    self._run_debug_mock(lf, name, record["task_id"], record["task_name"])
                    status = "stopped" if self._skip.is_set() else "success"
                else:
                    with runtime(aid, settings["global_log_level"]) as (root, env):
                        args = ["main.py"] + ([task] if task else [])
                        rc = run_child(
                            args,
                            env,
                            self._skip,
                            settings["account_timeout_minutes"] * 60,
                            root / "control.json",
                            stdout=lf,
                        )
                    lf.flush()
                    status = self._result(log_path, aid, rc)
                    lf.write(f"\n[WebUI] 任务退出码：{rc if rc is not None else '已请求停止'}\n")
        except Exception as exc:
            logging.exception("账号 %s 运行失败", aid)
            try:
                with log_path.open("a", encoding="utf-8") as lf:
                    lf.write(f"\n{now_str()} | ERROR | {type(exc).__name__}: {exc}\n")
            except OSError:
                logging.exception("无法写入账号运行日志")
        finally:
            with self._lock:
                if self.current is record:
                    record.update(status=status, end_time=now_str())
                    self.current = None
                    self._skip.clear()
                    try:
                        self._save_history_unlocked()
                    finally:
                        if not settings["debug_mode"]:
                            account_manager.update_account(
                                aid, last_run_at=record["end_time"], last_run_status=status
                            )

    def _result(self, path, aid, rc):
        updates = {}
        login_timeout = False
        with path.open(encoding="utf-8", errors="replace") as lines:
            for raw in lines:
                line = ANSI_ESCAPE_RE.sub("", raw)
                if "等待云游戏登录超时" in line or ("未登录" in line and "超时" in line):
                    updates["is_logged_in"] = False
                    login_timeout = True
                elif "检测到登录成功" in line:
                    updates["is_logged_in"] = True
                if "game_uid" not in updates and (match := GAME_UID_RE.search(line)):
                    updates.update(game_uid=match.group(1), is_logged_in=True)
        if updates:
            account_manager.update_account(aid, **updates)
        if rc is None or self._skip.is_set():
            return "stopped"
        return "success" if rc == 0 and not login_timeout else "error"

    def _run_debug_mock(
        self,
        lf,
        acc_name: str,
        task_id: str = "main",
        task_name: str = "完整运行",
    ) -> None:
        if task_id != "main":
            steps = [
                f"2026-11-11 04:00:01 | INFO | [调试模式] 正在加载账号「{acc_name}」的独立配置...",
                f"2026-11-11 04:00:02 | INFO | ──────────────────── 阶段：启动专项任务「{task_name}」 ────────────────────",
                "2026-11-11 04:00:03 | INFO | 正在启动 chrome 浏览器 (Headless)...",
                "2026-11-11 04:00:04 | INFO | 检测到登录成功，已进入游戏大世界画面",
                f"2026-11-11 04:00:05 | INFO | [调试模式] 正在模拟执行 {task_name} ({task_id})...",
                f"2026-11-11 04:00:07 | INFO | [调试模式] {task_name} 执行完成！",
                "2026-11-11 04:00:08 | INFO | 关闭浏览器成功",
            ]
        else:
            steps = [
                f"2026-11-11 04:00:01 | INFO | [调试模式] 正在加载账号「{acc_name}」的独立配置...",
                "2026-11-11 04:00:02 | INFO | ──────────────────── 阶段：启动云·星穹铁道 ────────────────────",
                "2026-11-11 04:00:03 | INFO | 正在启动 chrome 浏览器 (Headless)...",
                "2026-11-11 04:00:04 | INFO | 检测到登录成功，云游戏剩余时长：180 分钟",
                "2026-11-11 04:00:05 | INFO | ──────────────────── 阶段：清开拓力 ────────────────────",
                "2026-11-11 04:00:06 | INFO | 当前开拓力: 240/300，开始挑战拟造花萼（赤）...",
                "2026-11-11 04:00:07 | INFO | ──────────────────── 阶段：每日实训与奖励领取 ────────────────────",
                "2026-11-11 04:00:08 | INFO | 每日实训活跃度已满 500，成功领取星琼奖励！",
                "2026-11-11 04:00:09 | INFO | 关闭浏览器成功",
            ]
        for line in steps:
            if self._skip.is_set():
                break
            lf.write(now_str() + line[19:] + "\n")
            lf.flush()
            self._skip.wait(1)

    def _tick(self, now):
        with self._lock:
            if not self.settings["daily_run_enabled"]:
                self._pending_schedule = None
                return
            slot = now.strftime("%Y-%m-%d %H:%M")
            times = schedule_times(self.settings["daily_run_time"])
            if slot != self._last_scheduled and slot[-5:] in times:
                # 扫码或上一轮尚未退出时暂存一次，到空闲时执行，避免积压多轮。
                self._pending_schedule = self._last_scheduled = slot
            if self._pending_schedule and not jobs.kind:
                if self._pending_schedule[-5:] in times:
                    started, message = self.start_run()
                    if not started:
                        logging.warning("已跳过本次定时任务：%s", message)
                self._pending_schedule = None

    def _schedule_loop(self):
        while not self._shutdown.is_set():
            try:
                self._tick(datetime.datetime.now())
            except Exception:
                logging.exception("检查定时任务失败")
            self._shutdown.wait(10)

    def read_log_chunk(
        self,
        log_file: str,
        offset: int = 0,
        max_bytes: int = 131072,
    ) -> dict[str, Any]:
        """
        增量或尾部读取日志文件，大幅降低浏览器端轮询日志时的带宽与内存消耗。
        offset < 0 或首次未传时，若文件超过 max_bytes 则自动从尾部截取。
        """
        safe_name = os.path.basename(log_file)
        log_path = os.path.join(LOGS_DIR, safe_name)
        if not os.path.exists(log_path):
            return {
                "log_file": safe_name,
                "content": "",
                "offset": 0,
                "next_offset": 0,
                "total_size": 0,
                "truncated": False,
            }

        total_size = os.path.getsize(log_path)
        truncated = False
        read_start = max(0, offset)

        if offset < 0 or (offset == 0 and total_size > max_bytes):
            read_start = max(0, total_size - max_bytes)
            truncated = read_start > 0

        if read_start >= total_size:
            return {
                "log_file": safe_name,
                "content": "",
                "offset": read_start,
                "next_offset": total_size,
                "total_size": total_size,
                "truncated": False,
            }

        with open(log_path, "rb") as f:
            f.seek(read_start)
            raw_bytes = f.read(max_bytes)
            next_offset = f.tell()

        # 若从文件中间截断，丢弃首行可能被截半的 UTF-8 字符
        if truncated and b"\n" in raw_bytes:
            first_nl = raw_bytes.find(b"\n")
            raw_bytes = raw_bytes[first_nl + 1 :]

        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        content = ANSI_ESCAPE_RE.sub("", decoder.decode(raw_bytes, final=next_offset >= total_size))
        next_offset -= len(decoder.getstate()[0])
        return {
            "log_file": safe_name,
            "content": content,
            "offset": read_start,
            "next_offset": next_offset,
            "total_size": total_size,
            "truncated": truncated,
        }


scheduler = Scheduler()
