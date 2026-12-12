# WebUI 开发与验证

在仓库根目录运行命令。前端使用 Node.js 22 和 pnpm 9.15.9，Python 版本跟随上游。Docker 安装上游的 `docker` 依赖组，再安装 WebUI 依赖。源码运行可在已安装上游依赖的虚拟环境里使用以下命令。

```sh
uv pip install -r webui/requirements.txt
pnpm --dir webui install --frozen-lockfile
pnpm --dir webui run build
python webui/main.py
```

服务监听 8080 端口。请先设置 `WEBUI_TOKEN` 或 OIDC。源码部署默认将账号数据放在 `webui/data`，上游日志放在 `logs`。可通过 `WEBUI_DATA_DIR` 和 `WEBUI_LOG_DIR` 覆盖这两个位置。宿主机挂载约定见[部署说明](../README.md)。

## 运行边界

- `webui/main.py` 管理服务启停、缓存策略与静态页面。后端接口按基础设置、账号和任务分在 `backend/api.py`、`account_routes.py`、`run_routes.py`。
- 账号和邀请由服务进程管理。扫码子进程通过临时文件报告进度，进程退出后由服务校验身份并保存结果。状态轮询不会重写账号文件。
- `process_guard.py` 负责互斥、进程等待和清理。每次任务使用独立的 `M7A_DATA_DIR`、`M7A_LOG_DIR` 和已有的 `MARCH7TH_USER_PROFILE_DIR`。容器入口使用 tini 回收孤儿进程。
- `configs.py` 以用户 YAML 为基础补齐上游和 PushChan QQ 默认项。运行前保存快照，运行后只合并任务实际改变且用户没有同步编辑的值。不要在任务运行时删除 `runtime`。
- 前端 `useTaskEditor.js` 管理加载、切换和版本冲突。简洁模式的字段映射仍集中在 `TasksView.vue`。扫码和日志分别由 `useQrLogin.js`、`useRunLogs.js` 管理。

## 回归测试

```sh
uv pip install pytest httpx2
python -m pytest webui/tests/test_backend.py
python -m pytest tests/test_module/test_cloud_game.py tests/test_module/test_config.py tests/test_tasks/test_cloud_task_mode.py tests/test_utils/test_data_paths.py tests/test_module/test_notification
```

先构建前端，将 `WEBUI_TEST_BROWSER` 和 `WEBUI_TEST_DRIVER` 分别设为本机 Chrome 和配套 ChromeDriver 的绝对路径，再运行以下测试。

```sh
python -m pytest webui/tests/test_ui.py webui/tests/test_browser.py
```

测试使用临时账号、临时浏览器目录和本地 HTTP 页面。界面测试模拟扫码子进程。浏览器测试通过上游控制器实际启停 Chrome 并验证两个账号的数据隔离。真实游戏扫码、OIDC 服务和推送渠道需另行联调。
