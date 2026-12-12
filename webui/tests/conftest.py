"""独立测试进程使用临时挂载，避免读取或改写本机账号。"""

import importlib
import sys

import pytest


@pytest.fixture
def isolated_data(tmp_path, monkeypatch):
    monkeypatch.setenv("WEBUI_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("WEBUI_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("WEBUI_TOKEN", "test-admin")
    for name in ("OIDC_ENDPOINT", "OIDC_ISSUER", "OIDC_DISCOVERY_URL"):
        monkeypatch.delenv(name, raising=False)
    for key in list(sys.modules):
        if key.startswith("webui.backend") or key == "webui.main":
            monkeypatch.delitem(sys.modules, key)
    return tmp_path / "data"


@pytest.fixture
def service(isolated_data):
    return importlib.import_module("webui.main")


@pytest.fixture
def client(service):
    from fastapi.testclient import TestClient

    with TestClient(service.app, headers={"Authorization": "Bearer test-admin"}) as session:
        yield session
