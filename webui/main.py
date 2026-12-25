import os
import sys
from contextlib import asynccontextmanager

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# 保留旧版源码部署的兼容入口。上游锁定的 typing_extensions 4.15 尚未导出小写别名。
import typing_extensions

if not hasattr(typing_extensions, "sentinel") and hasattr(typing_extensions, "Sentinel"):
    typing_extensions.sentinel = typing_extensions.Sentinel

from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from webui.backend.api import get_ui_theme, router
from webui.backend.configs import ConfigConflict
from webui.backend.scheduler import scheduler
from webui.backend.storage import ROOT


@asynccontextmanager
async def lifespan(app):
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown()


app = FastAPI(title="March7thAssistant Docker Enhance WebUI", lifespan=lifespan)
app.include_router(router)


@app.exception_handler(ValueError)
async def invalid_config(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409 if isinstance(exc, ConfigConflict) else 400)


app.add_middleware(GZipMiddleware, minimum_size=500)


class CDNCacheControlMiddleware(BaseHTTPMiddleware):
    """
    CDN 与浏览器缓存控制中间件：
    1. /api/*：严格禁止任何公共与私有持久缓存，避免 CDN 错误缓存用户身份与敏感业务数据。
    2. /assets/*：Vite 构建生成的带 hash 静态资源，设置 1 年强缓存与 immutable。
    3. / 与 *.html：永不强缓存，确保用户始终能加载最新的 index.html、动态注入的主题配置及最新 assets hash。
    4. 其他静态资源：默认设置合理协商或短期缓存。
    """

    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        path = request.url.path

        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        elif path.startswith("/assets/"):
            if request.method in ("GET", "HEAD") and response.status_code == 200:
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif (
            path == "/"
            or path.endswith(".html")
            or response.headers.get("content-type", "").startswith("text/html")
        ):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"

        return response


app.add_middleware(CDNCacheControlMiddleware)


# ==================== 前端静态资源托管 ====================

STATIC_DIR = ROOT / "webui/static"
if (STATIC_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")


@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")
    index = STATIC_DIR / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=503, detail="前端尚未构建，请在 webui 目录执行 pnpm run build")
    candidate = (STATIC_DIR / full_path).resolve()
    if candidate != index and candidate.is_relative_to(STATIC_DIR) and candidate.is_file():
        return FileResponse(candidate, headers={"Cache-Control": "public, max-age=3600, must-revalidate"})
    html = index.read_text(encoding="utf-8")
    theme = f'<script>window.__M7A_COLOR_THEME__ = "{get_ui_theme()}";</script>'
    return HTMLResponse(html.replace("</head>", theme + "</head>", 1))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8080)
