import json
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Response
from pydantic import BaseModel

from webui.backend.account_manager import account_manager
from webui.backend.auth import (
    AuthContext,
    ensure_account_access,
    get_oidc_settings,
    login_with_token,
    require_admin,
    require_authorized,
)
from webui.backend.process_guard import jobs
from webui.backend.qr_login import qr_login
from webui.backend.storage import ROOT

router = APIRouter()


class AccountCreateRequest(BaseModel):
    name: str
    username: str | None = ""
    generate_invite: bool | None = False


class InviteCreateRequest(BaseModel):
    account_id: str


class AccountUpdateRequest(BaseModel):
    name: str | None = None
    username: str | None = None
    enabled: bool | None = None
    order: int | None = None


class AccountReorderRequest(BaseModel):
    account_ids: list[str]


class RawYamlUpdateRequest(BaseModel):
    revision: str | None = None
    raw_yaml: str


# ==================== 账号管理接口 ====================


@router.get("/api/accounts")
def api_list_accounts(ctx: AuthContext = Depends(require_authorized)):
    return visible_accounts(ctx)


def visible_accounts(ctx):
    all_accounts = account_manager.get_accounts()
    if ctx.role == "admin":
        return [_public_account(a, ctx) for a in all_accounts]
    allowed = set(ctx.account_ids)
    return [_public_account(a, ctx) for a in all_accounts if a["id"] in allowed]


def _public_account(account, ctx):
    if ctx.role != "admin" or ctx.mode != "token":
        account.pop("secret_key", None)
    return account


@router.post("/api/accounts")
def api_create_account(
    req: AccountCreateRequest,
    ctx: AuthContext = Depends(require_admin),
):
    effective_username = "" if req.generate_invite else (req.username or "")
    acc = account_manager.add_account(name=req.name, username=effective_username)
    if req.generate_invite:
        inv = account_manager.create_invite(acc["id"])
        acc["invite"] = inv
    return _public_account(acc, ctx)


# ==================== 邀请链接管理与认领接口 ====================


@router.get("/api/invites")
def api_list_invites(ctx: AuthContext = Depends(require_admin)):
    return account_manager.list_invites()


@router.post("/api/invites")
def api_create_invite(
    req: InviteCreateRequest,
    ctx: AuthContext = Depends(require_admin),
):
    inv = account_manager.create_invite(req.account_id)
    if not inv:
        raise HTTPException(status_code=404, detail="未找到对应的游戏账号")
    return inv


@router.post("/api/invites/{code}/refresh")
def api_refresh_invite(
    code: str,
    ctx: AuthContext = Depends(require_admin),
):
    inv = account_manager.refresh_invite(code)
    if not inv:
        raise HTTPException(status_code=404, detail="未找到该邀请链接")
    return inv


@router.delete("/api/invites/{code}")
def api_delete_invite(
    code: str,
    ctx: AuthContext = Depends(require_admin),
):
    if not account_manager.delete_invite(code):
        raise HTTPException(status_code=404, detail="未找到该邀请链接")
    return {"status": "ok"}


@router.get("/api/invites/{code}")
def api_get_invite_public(code: str):
    inv = account_manager.get_invite(code)
    if not inv:
        raise HTTPException(status_code=404, detail="邀请链接不存在或已被删除")
    oidc = get_oidc_settings()
    return {
        "code": inv["code"],
        "account_id": inv["account_id"],
        "account_name": inv["account_name"],
        "status": inv["status"],
        "expires_at": inv["expires_at"],
        "expires_at_str": inv["expires_at_str"],
        "used": inv["used"],
        "auth_mode": "oidc" if oidc["enabled"] else "token",
        "auth_brand": oidc["brand"] if oidc["enabled"] else "",
    }


@router.post("/api/invites/{code}/claim")
def api_claim_invite(code: str):
    oidc = get_oidc_settings()
    if oidc["enabled"]:
        raise HTTPException(status_code=400, detail="当前启用了 OIDC 模式，请通过 OIDC 登录完成绑定")
    try:
        claim_res = account_manager.claim_invite(code, username="")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    acc = claim_res["account"]
    login_data = login_with_token(acc["secret_key"])
    return {
        **login_data,
        "secret_key": acc["secret_key"],
        "account_name": acc["name"],
        "invite": claim_res["invite"],
    }


@router.put("/api/accounts/reorder")
def api_reorder_accounts(
    req: AccountReorderRequest,
    ctx: AuthContext = Depends(require_admin),
):
    account_manager.reorder_accounts(req.account_ids)
    return {"status": "ok"}


@router.put("/api/accounts/{account_id}")
def api_update_account(
    account_id: str,
    req: AccountUpdateRequest,
    ctx: AuthContext = Depends(require_authorized),
):
    ensure_account_access(ctx, account_id)
    updates = req.model_dump(exclude_unset=True)
    # 普通用户不允许自行篡改 OIDC 绑定用户名或排序
    if ctx.role != "admin":
        updates.pop("username", None)
        updates.pop("order", None)

    acc = account_manager.update_account(account_id, **updates)
    if not acc:
        raise HTTPException(status_code=404, detail="未找到该账号")
    return _public_account(acc, ctx)


@router.post("/api/accounts/{account_id}/regenerate_key")
def api_regenerate_account_key(
    account_id: str,
    ctx: AuthContext = Depends(require_admin),
):
    new_key = account_manager.regenerate_secret_key(account_id)
    if not new_key:
        raise HTTPException(status_code=404, detail="未找到该账号")
    return {"status": "ok", "secret_key": new_key}


@router.delete("/api/accounts/{account_id}")
def api_delete_account(
    account_id: str,
    ctx: AuthContext = Depends(require_admin),
):
    with jobs.lock:
        if account_id in jobs.accounts:
            raise HTTPException(status_code=409, detail="该账号正在排队、运行或扫码，请结束后再删除")
        if not account_manager.delete_account(account_id):
            raise HTTPException(status_code=404, detail="未找到该账号")
        qr_login.results.pop(account_id, None)
    return {"status": "ok"}


# ==================== 单账号独立配置接口 ====================


@router.get("/api/options")
def api_get_options(ctx: AuthContext = Depends(require_authorized)):
    directory = ROOT / "assets/config"
    instances = json.loads((directory / "instance_names.json").read_text(encoding="utf-8"))
    characters = json.loads((directory / "character_names.json").read_text(encoding="utf-8"))
    return {"instances": instances, "characters": characters}


@router.get("/api/accounts/{account_id}/config")
def api_get_account_config(
    account_id: str,
    editor: bool = False,
    ctx: AuthContext = Depends(require_authorized),
):
    ensure_account_access(ctx, account_id)
    if not account_manager.get_account(account_id):
        raise HTTPException(status_code=404, detail="未找到该账号")
    return account_manager.get_account_config(account_id, editor=editor)


@router.put("/api/accounts/{account_id}/config")
def api_save_account_config(
    account_id: str,
    payload: dict[str, Any] = Body(...),
    ctx: AuthContext = Depends(require_authorized),
):
    ensure_account_access(ctx, account_id)
    if not account_manager.get_account(account_id):
        raise HTTPException(status_code=404, detail="未找到该账号")
    patch = payload.get("config", payload)
    if not isinstance(patch, dict):
        raise HTTPException(status_code=400, detail="配置必须是 JSON 对象")
    result = account_manager.save_account_config_dict(account_id, patch, payload.get("revision"))
    return {"status": "ok", **result}


@router.put("/api/accounts/{account_id}/config/raw")
def api_save_account_config_raw(
    account_id: str,
    req: RawYamlUpdateRequest,
    ctx: AuthContext = Depends(require_authorized),
):
    ensure_account_access(ctx, account_id)
    if not account_manager.get_account(account_id):
        raise HTTPException(status_code=404, detail="未找到该账号")
    result = account_manager.save_account_config_raw(account_id, req.raw_yaml, req.revision)
    return {"status": "ok", **result}


@router.post("/api/accounts/{account_id}/config/reset")
def api_reset_account_config(
    account_id: str,
    revision: str | None = None,
    ctx: AuthContext = Depends(require_authorized),
):
    ensure_account_access(ctx, account_id)
    if not account_manager.get_account(account_id):
        raise HTTPException(status_code=404, detail="未找到该账号")
    result = account_manager.reset_account_config(account_id, revision)
    return {"status": "ok", **result}


# 扫码接口保留旧路径。新前端附带会话 ID，避免延迟的关闭请求终止下一次扫码。


@router.post("/api/accounts/{account_id}/qr_login/start")
def api_start_qr_login(
    account_id: str, reset_session: bool = False, ctx: AuthContext = Depends(require_authorized)
):
    ensure_account_access(ctx, account_id)
    try:
        session = qr_login.start(account_id, reset_session)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"status": "ok", "session": session, "message": "已启动扫码登录向导"}


@router.get("/api/accounts/{account_id}/qr_login/status")
def api_get_qr_login_status(
    account_id: str, session: str | None = None, ctx: AuthContext = Depends(require_authorized)
):
    ensure_account_access(ctx, account_id)
    return qr_login.status(account_id, session)


@router.get("/api/accounts/{account_id}/qr_login/image")
def api_get_qr_login_image(
    account_id: str, session: str | None = None, ctx: AuthContext = Depends(require_authorized)
):
    ensure_account_access(ctx, account_id)
    image = qr_login.image(account_id, session)
    if not image:
        raise HTTPException(status_code=404, detail="二维码图片尚未生成")
    return Response(image, media_type="image/png")


@router.post("/api/accounts/{account_id}/qr_login/stop")
def api_stop_qr_login(account_id: str, session: str | None = None, ctx: AuthContext = Depends(require_authorized)):
    ensure_account_access(ctx, account_id)
    qr_login.stop(account_id, session)
    return {"status": "ok"}
