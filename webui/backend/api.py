from typing import Any

from fastapi import APIRouter, Body, Depends, Query
from pydantic import BaseModel

from webui.backend.account_routes import router as accounts_router
from webui.backend.account_routes import visible_accounts
from webui.backend.auth import (
    AuthContext,
    build_oidc_authorize_url,
    exchange_oidc_code,
    get_current_session,
    get_oidc_settings,
    login_with_token,
    require_admin,
    require_authorized,
)
from webui.backend.run_routes import router as runs_router
from webui.backend.scheduler import normalize_ui_theme, scheduler

router = APIRouter()
router.include_router(accounts_router)
router.include_router(runs_router)


class TokenLoginRequest(BaseModel):
    token: str


class OIDCCallbackRequest(BaseModel):
    code: str
    state: str
    redirect_uri: str | None = None


# ==================== 认证与前端主题接口 ====================


def get_ui_theme() -> str:
    """
    返回当前生效的 M3E 配色主题 ID（default / march7th / evernight / tenghuang / hyacine / cyrene）。
    优先读取全局设置，未持久化时回退环境变量 WEBUI_THEME，默认 default。
    """
    return normalize_ui_theme(scheduler.settings.get("ui_theme"))


@router.get("/api/auth/config")
def api_auth_config():
    oidc = get_oidc_settings()
    return {
        "mode": "oidc" if oidc["enabled"] else "token",
        "brand": oidc["brand"] if oidc["enabled"] else "",
        "ui_theme": get_ui_theme(),
    }


@router.get("/api/auth/oidc/authorize")
def api_oidc_authorize(
    redirect_uri: str = Query(...),
    invite_code: str | None = Query(default=None),
):
    return build_oidc_authorize_url(redirect_uri, invite_code=invite_code)


@router.post("/api/auth/oidc/callback")
def api_oidc_callback(req: OIDCCallbackRequest):
    return exchange_oidc_code(req.code, req.state, req.redirect_uri)


@router.post("/api/auth/token")
def api_token_login(req: TokenLoginRequest):
    return login_with_token(req.token)


@router.get("/api/auth/me")
def api_auth_me(ctx: AuthContext = Depends(get_current_session)):
    oidc = get_oidc_settings()
    return {
        "mode": ctx.mode,
        "brand": oidc["brand"] if ctx.mode == "oidc" else "",
        "role": ctx.role,
        "username": ctx.username,
        "display_name": ctx.display_name,
        "avatar": ctx.avatar,
        "account_ids": ctx.account_ids,
        "account_id": ctx.primary_account_id,
    }


# ==================== 状态与全局调度设置 ====================


@router.get("/api/status")
def api_get_status(ctx: AuthContext = Depends(require_authorized)):
    return {
        "ui_theme": get_ui_theme(),
        "auth": api_auth_me(ctx),
        "scheduler": scheduler.get_status(ctx.role, ctx.account_ids),
        "accounts": visible_accounts(ctx),
    }


@router.get("/api/settings")
def api_get_settings(ctx: AuthContext = Depends(require_admin)):
    return scheduler.settings


@router.put("/api/settings")
def api_update_settings(
    settings_data: dict[str, Any] = Body(...),
    ctx: AuthContext = Depends(require_admin),
):
    updated = scheduler.update_settings(settings_data)
    return {"status": "ok", "settings": updated}
