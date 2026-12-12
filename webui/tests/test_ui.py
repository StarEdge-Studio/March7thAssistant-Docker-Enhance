"""可选的本地端到端测试，使用临时浏览器和测试账号，不启动游戏。"""

import os
import socket
import threading
import time
from pathlib import Path

import pytest


@pytest.mark.skipif(not os.getenv("WEBUI_TEST_DRIVER"), reason="需要指定本地 ChromeDriver")
def test_editor_and_navigation(service, monkeypatch):
    import uvicorn
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as ec
    from selenium.webdriver.support.ui import Select, WebDriverWait

    from webui.backend.account_manager import account_manager
    from webui.backend.storage import LOGS_DIR

    def qr_child(args, env, cancel, timeout, control):
        assert cancel.wait(10)

    monkeypatch.setattr("webui.backend.qr_login.run_child", qr_child)
    assert Path("webui/static/index.html").exists(), "请先构建 WebUI"
    a = account_manager.add_account("Alice")["id"]
    b = account_manager.add_account("Bob")["id"]
    other = account_manager.add_account("Other")["id"]
    before = account_manager.get_account_config(a)["config"]["build_target_enable"]
    LOGS_DIR.mkdir(exist_ok=True)
    sample = LOGS_DIR / "sample.log"
    sample.write_bytes(b"12:00:00 | INFO | visible-info\n12:00:01 | DEBUG | hidden-debug\n")
    options = webdriver.ChromeOptions()
    options.binary_location = os.environ["WEBUI_TEST_BROWSER"]
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1440,950")
    options.add_argument("--disable-background-networking")
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    driver = Service(os.environ["WEBUI_TEST_DRIVER"])
    with socket.socket() as sock, webdriver.Chrome(options=options, service=driver) as browser:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(service.app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            wait = WebDriverWait(browser, 10)
            wait.until(lambda _: server.started)
            service.scheduler.history = [
                dict(run_id="sample", account_id=a, log_file=sample.name, status="running", start_time="2026-11-01 12:00:00")
            ]
            base = f"http://127.0.0.1:{sock.getsockname()[1]}/#/"
            browser.get(base + "login")

            def find(selector):
                return wait.until(ec.visibility_of_element_located((By.CSS_SELECTOR, selector)))

            def click(label):
                wait.until(
                    ec.element_to_be_clickable((By.XPATH, f"//button[normalize-space(.)='{label}']"))
                ).click()

            field = find("form input")
            browser.execute_script("localStorage.setItem('m7a_notice_accepted_admin_v1', '1')")
            browser.execute_script("localStorage.setItem('m7a_show_debug', 'true')")
            field.send_keys("test-admin")
            find("form button[type=submit]").click()
            find("main select")
            wait.until(lambda _: "visible-info" in find("main").text)
            assert "hidden-debug" not in find("main").text
            find('button[title*="DEBUG"][aria-pressed=false]').click()
            wait.until(lambda _: "hidden-debug" in find("main").text)
            find('button[title*="DEBUG"][aria-pressed=true]').click()
            wait.until(lambda _: "visible-info" in find("main").text and "hidden-debug" not in find("main").text)
            # 两次增量各自不到 256 KiB，合并后应按字节淘汰最早的行。
            for marker in ("first-batch", "last-batch"):
                with sample.open("ab") as stream:
                    stream.write((marker + "中文" * 22500 + "\n").encode())
                wait.until(lambda _: marker in find("main").get_attribute("textContent"))
            text = find("main").get_attribute("textContent")
            assert "256 KiB" in text and "first-batch" not in text
            service.scheduler.history[0]["status"] = "success"
            browser.get(base + "tasks?account_id=" + a)
            switch = "main button[role=switch]"
            find(switch).click()
            # 模拟另一个管理页面删除无关账号，轮询更新后当前账号的编辑应保留。
            account_manager.delete_account(other)
            wait.until(lambda _: len(Select(find("main select")).options) == 2)
            assert Select(find("main select")).first_selected_option.get_attribute("value") == a
            assert find(switch).get_attribute("aria-checked") != str(before).lower()
            click("高级模式")
            click("取消")
            click("保存配置 *")
            wait.until(lambda _: account_manager.get_account_config(a)["config"]["build_target_enable"] != before)
            wait.until(ec.element_to_be_clickable((By.XPATH, "//button[normalize-space(.)='保存配置']")))
            Select(find("main select")).select_by_value(b)
            wait.until(lambda d: find(switch).get_attribute("aria-checked") == str(before).lower())
            click("高级模式")
            assert "build_target_enable" in find("main textarea").get_attribute("value")
            browser.get(base + "settings")
            find("main input[type=number]")
            assert "单账号运行时限" in find("main").text
            palettes = browser.find_elements(By.CSS_SELECTOR, "main [data-palette]")
            assert [p.get_attribute("data-palette") for p in palettes] == [
                "default",
                "march7th",
                "evernight",
                "tenghuang",
                "firefly",
                "cyrene",
            ]
            for palette in palettes:
                palette.click()
                assert find("html").get_attribute("data-m3e-theme") == palette.get_attribute("data-palette")
            find('[data-palette="firefly"]').click()
            click("保存设置")
            wait.until(lambda _: service.scheduler.settings["ui_theme"] == "firefly")
            browser.refresh()
            find('button[aria-pressed=true] [data-palette="firefly"]')
            assert find("html").get_attribute("data-m3e-theme") == "firefly"
            browser.get(base + "accounts")
            wait.until(lambda _: "Alice" in find("main").text)
            click("邀请链接")
            find(".m3-dialog-panel button").click()
            wait.until(ec.invisibility_of_element_located((By.CSS_SELECTOR, ".m3-dialog-panel")))
            click("扫码登录")
            find(".m3-dialog-panel button").click()
            wait.until(lambda _: not service.scheduler.get_status("admin", [])["qr_running"])
            browser.set_window_size(390, 844)
            browser.get(base + "special")
            wait.until(lambda _: "限时与一次性玩法" in find("main").text)
            time.sleep(0.5)
            assert browser.execute_script("return document.body.scrollWidth <= window.innerWidth")
            errors = [
                x for x in browser.get_log("browser") if x["level"] == "SEVERE" and "favicon" not in x["message"]
            ]
            assert not errors, errors
        except Exception:
            print(browser.current_url, browser.find_element(By.TAG_NAME, "body").text[:800])
            print(browser.get_log("browser")[-5:])
            raise
        finally:
            server.should_exit = True
            thread.join(5)
