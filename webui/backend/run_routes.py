import os
import sys
import time
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from module.connection_values import configured_backend, configured_profile
from module.special_catalog import BY_ACTION, BY_ID, SPECIAL_TASKS
from webui.backend.account_manager import account_manager
from webui.backend.account_routes import visible_accounts
from webui.backend.auth import (
    AuthContext,
    ensure_account_access,
    require_authorized,
)
from webui.backend.configs import RUNTIME_OVERRIDES
from webui.backend.run_logs import LOG_LIMIT
from webui.backend.scheduler import scheduler
from webui.backend.storage import LOGS_DIR

router = APIRouter()


class RunStartRequest(BaseModel):
    account_id: str | None = None
    task_id: str | None = None


class SpecialDoneRequest(BaseModel):
    done: bool


ALLOWED_SPECIAL_ACTIONS = {act for task in SPECIAL_TASKS for act in task.actions if act != "unknowabletemp"}


def _evaluate_special_task(
    task: Any,
    account_id: str,
    plain_cfg: dict[str, Any],
    history_items: list[dict[str, Any]],
) -> dict[str, Any]:
    runtime_ns = SimpleNamespace(**{**plain_cfg, **RUNTIME_OVERRIDES})
    backend = configured_backend(runtime_ns)
    profile = configured_profile(runtime_ns)

    supported = True
    checks: list[dict[str, str]] = []
    if "local" in task.requires and (sys.platform != "win32" or backend != "local"):
        supported = False
        checks.append({"state": "fail", "text": "需要 Windows 本地客户端，当前容器为云游戏模式"})
    if "pc" in task.requires:
        if profile == "touch_720":
            supported = False
            checks.append(
                {"state": "fail", "text": "当前账号配置为触屏界面（touch_720），需要电脑版界面（pc_1080）"}
            )
        else:
            checks.append({"state": "ok", "text": f"运行方式：云·星穹铁道（{profile}）"})
    for note in task.notes:
        checks.append({"state": "note", "text": note})

    raw_done = plain_cfg.get(task.done_key, 0) or 0
    try:
        done_at = float(raw_done)
    except (TypeError, ValueError):
        done_at = 0.0

    ended = bool(task.ended())
    last_run = None
    for rec in history_items:
        if rec.get("account_id") == account_id and rec.get("task_id") in task.actions:
            last_run = {
                "run_id": rec.get("run_id"),
                "task_id": rec.get("task_id"),
                "status": rec.get("status"),
                "start_time": rec.get("start_time"),
                "end_time": rec.get("end_time"),
                "log_file": rec.get("log_file"),
            }
            break

    return {
        "id": task.id,
        "name": task.name,
        "description": task.description,
        "action": task.action,
        "actions": [{"action": act, "label": lbl} for act, lbl in task.menu if act != "unknowabletemp"],
        "done_key": task.done_key,
        "done_at": done_at,
        "is_done": done_at > 0,
        "ended": ended,
        "deadline": task.deadline if task.ends is not None else "",
        "days_left": task.days_left() if task.ends is not None else None,
        "supported": supported,
        "checks": checks,
        "last_run": last_run,
    }


@router.post("/api/run/start")
def api_start_run(
    req: RunStartRequest | None = Body(default=None),
    ctx: AuthContext = Depends(require_authorized),
):
    target_account_id = req.account_id if req else None
    requested_task_id = (req.task_id or "").strip() if req and req.task_id else None
    allowed_account_ids: list[str] | None = None

    if requested_task_id == "main":
        requested_task_id = None

    task_label: str | None = None
    if requested_task_id:
        if requested_task_id not in ALLOWED_SPECIAL_ACTIONS:
            raise HTTPException(status_code=400, detail=f"不支持的专项任务类型: {requested_task_id}")
        task_label = BY_ACTION[requested_task_id].name

    if ctx.role != "admin":
        if not scheduler.settings.get("allow_user_manual_run", True):
            raise HTTPException(status_code=403, detail="管理员已关闭用户手动运行权限")
        if not ctx.account_ids:
            raise HTTPException(status_code=403, detail="当前未绑定任何可用账号")
        if target_account_id:
            ensure_account_access(ctx, target_account_id)
        elif len(ctx.account_ids) == 1:
            target_account_id = ctx.primary_account_id
        else:
            allowed_account_ids = list(ctx.account_ids)

    if requested_task_id:
        if not target_account_id:
            raise HTTPException(status_code=400, detail="运行专项任务必须指定一个目标账号")
        acc = account_manager.get_account(target_account_id)
        if not acc:
            raise HTTPException(status_code=404, detail="未找到目标游戏账号")
        ensure_account_access(ctx, target_account_id)
        cfg_data = account_manager.get_account_config(target_account_id)
        plain_cfg = cfg_data.get("config", {})
        spec_info = _evaluate_special_task(BY_ACTION[requested_task_id], target_account_id, plain_cfg, [])
        if not spec_info["supported"]:
            fail_msgs = [c["text"] for c in spec_info["checks"] if c["state"] == "fail"]
            raise HTTPException(
                status_code=400, detail=fail_msgs[0] if fail_msgs else "当前运行方式不支持该专项任务"
            )

    ok, msg = scheduler.start_run(
        account_id=target_account_id,
        allowed_account_ids=allowed_account_ids,
        task_id=requested_task_id,
        task_label=task_label,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "ok", "message": msg}


@router.post("/api/run/stop")
def api_stop_run(run_id: str | None = None, ctx: AuthContext = Depends(require_authorized)):
    try:
        ok, msg = scheduler.stop_run(None if ctx.role == "admin" else ctx.account_ids, run_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "ok", "message": msg}


@router.get("/api/special")
def api_get_special_tasks(
    account_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_authorized),
):
    accounts = visible_accounts(ctx)
    target_account_id = account_id
    if target_account_id:
        ensure_account_access(ctx, target_account_id)
        if not any(a["id"] == target_account_id for a in accounts):
            raise HTTPException(status_code=404, detail="未找到该账号")
    elif accounts:
        target_account_id = accounts[0]["id"]

    choices = {
        "unknowable_mode": ["分形档案", "庸众集"],
        "unknowable_tendency": ["终结技", "持续伤害", "追加攻击", "击破"],
    }

    if not target_account_id:
        return {
            "account_id": None,
            "tasks": [],
            "choices": choices,
            "config": {},
        }

    cfg_data = account_manager.get_account_config(target_account_id)
    plain_cfg = cfg_data.get("config", {})
    history_items = scheduler.get_history_for_context(ctx.role, ctx.account_ids)
    tasks = [_evaluate_special_task(t, target_account_id, plain_cfg, history_items) for t in SPECIAL_TASKS]
    return {
        "account_id": target_account_id,
        "tasks": tasks,
        "choices": choices,
        "config": plain_cfg,
        "revision": cfg_data["revision"],
    }


@router.put("/api/accounts/{account_id}/special/{task_id}/done")
def api_set_special_task_done(
    account_id: str,
    task_id: str,
    req: SpecialDoneRequest,
    ctx: AuthContext = Depends(require_authorized),
):
    if task_id not in BY_ID:
        raise HTTPException(status_code=404, detail=f"未知专项任务: {task_id}")
    ensure_account_access(ctx, account_id)
    if not account_manager.get_account(account_id):
        raise HTTPException(status_code=404, detail="未找到该账号")

    done_key = BY_ID[task_id].done_key
    new_val = int(time.time()) if req.done else 0
    result = account_manager.save_account_config_dict(account_id, {done_key: new_val})
    return {"status": "ok", "done_at": new_val, **result}


# ==================== 历史与增量日志接口 ====================


def _verify_log_access(ctx: AuthContext, log_file: str) -> str:
    safe_name = os.path.basename(log_file)
    if ctx.role != "admin":
        allowed = any(
            safe_name == item["log_file"] for item in scheduler.get_history_for_context(ctx.role, ctx.account_ids)
        )
        if not allowed:
            raise HTTPException(status_code=403, detail="无权查看该账号的运行日志")
    return safe_name


@router.get("/api/history")
def api_get_history(ctx: AuthContext = Depends(require_authorized)):
    return scheduler.get_history_for_context(ctx.role, ctx.account_ids)


@router.get("/api/logs/{log_file}")
def api_get_log_chunk(
    log_file: str,
    offset: int = Query(0, description="读取起始字节偏移量，负数表示仅读取尾部"),
    max_bytes: int = Query(LOG_LIMIT, ge=4096, le=LOG_LIMIT),
    include_debug: bool = Query(False, description="包含 DEBUG 级别日志"),
    ctx: AuthContext = Depends(require_authorized),
):
    safe_name = _verify_log_access(ctx, log_file)
    return scheduler.read_log_chunk(safe_name, offset=offset, max_bytes=max_bytes, include_debug=include_debug)


@router.get("/api/logs/{log_file}/download")
def api_download_log(
    log_file: str,
    ctx: AuthContext = Depends(require_authorized),
):
    safe_name = _verify_log_access(ctx, log_file)
    log_path = os.path.join(LOGS_DIR, safe_name)
    if not os.path.exists(log_path):
        raise HTTPException(status_code=404, detail="日志文件不存在")
    return FileResponse(
        log_path,
        media_type="text/plain; charset=utf-8",
        filename=safe_name,
    )
