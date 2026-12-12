"""在装有上游运行依赖的环境下执行。只会访问临时本地站点。"""

import os
import threading

import pytest


@pytest.mark.skipif(not os.getenv("WEBUI_TEST_DRIVER"), reason="需要本地浏览器和驱动")
def test_managed_chrome_profiles(isolated_data, monkeypatch):
    monkeypatch.setenv("MARCH7TH_NO_RUN_IMMEDIATELY", "true")
    from webui.backend.account_manager import account_manager
    from webui.backend.process_guard import run_child, runtime
    from webui.backend.storage import DATA_DIR

    pytest.importorskip("PIL")
    assert DATA_DIR == isolated_data.resolve()
    aid = account_manager.add_account("Local")["id"]
    account_manager.save_account_config_dict(aid, {"notify_pushchanqq_openid": "local-test"})
    with runtime(aid) as (root, env):
        env.update(
            MARCH7TH_DRIVER_PATH=os.environ["WEBUI_TEST_DRIVER"],
            MARCH7TH_BROWSER_PATH=os.environ["WEBUI_TEST_BROWSER"],
        )
        assert run_child(["-c", WORKER], env, threading.Event(), 50, root / "control.json") == 0
    assert not (root / "before.yaml").exists()


WORKER = """
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from module.game import cloud_game
from module.game.cloud import CloudGameController

assert cloud_game.cfg.notify_pushchanqq_openid == "local-test"
assert cloud_game.cfg.control_backend == "cloud"
assert cloud_game.cfg.browser_persistent_enable
assert not cloud_game.cfg.no_run_immediately

class LocalPage(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b'<div id="app"><div class="home-wrapper"><picture>'
                         b'<img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==">'
                         b'</picture></div></div>')

with ThreadingHTTPServer(("127.0.0.1", 0), LocalPage) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    cloud_game.GAME_URL = f"http://127.0.0.1:{server.server_port}/"
    cloud_game.MAX_RETRIES = 0
    key = "MARCH7TH_USER_PROFILE_DIR"
    profile = os.environ[key]
    other = CloudGameController(cloud_game.cfg, cloud_game.logger)
    other.GAME_URL = cloud_game.GAME_URL
    try:
        assert cloud_game.start_game_process(headless=True)
        cloud_game.driver.execute_script("localStorage.setItem('sample','one')")
        os.environ[key] = str(Path(profile).with_name("two"))
        assert other.start_game_process(headless=True)
        assert other.driver.execute_script("return localStorage.getItem('sample')") is None
        other.driver.execute_script("localStorage.setItem('sample','two')")
        assert other.stop_game()
        other._clean_at_exit()
        assert cloud_game.driver.execute_script("return localStorage.getItem('sample')") == "one"
        os.environ[key] = profile
        assert cloud_game.stop_game()
        assert cloud_game.start_game_process(headless=True)
        assert cloud_game.driver.execute_script("return localStorage.getItem('sample')") == "one"
    finally:
        other.stop_game()
        os.environ[key] = profile
        cloud_game.stop_game()
        server.shutdown()
"""
