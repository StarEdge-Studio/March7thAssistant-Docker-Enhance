import datetime
import os
import threading
import time
import zipfile
from pathlib import Path

import pytest


def wait_until(check, seconds=8):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.05)
    pytest.fail("等待状态变化超时")


def add(client, name):
    response = client.post("/api/accounts", json={"name": name})
    assert response.status_code == 200
    return response.json()


def test_legacy_deployment_and_roundtrip(client):
    from webui.backend.account_manager import AccountManager
    from webui.backend.process_guard import runtime
    from webui.backend.storage import DATA_DIR

    aid = add(client, "A")["id"]
    path = DATA_DIR / "configs" / f"{aid}.yaml"
    path.write_text(
        "# custom\ncontrol_backend: local\nnotify_pushchanqq_enable: true\nlegacy_key: 123\npower_plan: []\n",
        encoding="utf-8",
    )
    original = path.read_bytes()
    mgr = AccountManager()
    cfg = mgr.get_account_config(aid)
    assert cfg["config"]["notify_pushchanqq_enable"]
    assert cfg["config"]["legacy_key"] == 123
    assert original == path.read_bytes()
    with runtime(aid) as (root, env):
        assert Path(env["MARCH7TH_USER_PROFILE_DIR"]) == DATA_DIR / "profiles" / aid
        assert root == DATA_DIR / "runtime" / aid
        assert "WEBUI_TOKEN" not in env
        assert Path(env["M7A_LOG_DIR"]).name == aid
        assert "control_backend: cloud" in (root / "config.yaml").read_text(encoding="utf-8")
    assert path.read_bytes() == original


def test_runtime_merge_and_stale_editor(client):
    from webui.backend.account_manager import account_manager as mgr
    from webui.backend.configs import _dump_yaml_str, parse

    aid = add(client, "first")["id"]
    url = f"/api/accounts/{aid}/config"
    first = client.get(url).json()
    root = mgr.prepare_runtime_config(aid)
    path = root / "config.yaml"
    during = parse(path.read_text(encoding="utf-8"))
    during["power_plan"] = [["child"]]
    during["already_used_codes"] = ["one"]
    during["after_finish"] = "Loop"
    path.write_text(_dump_yaml_str(during), encoding="utf-8")
    change = {"config": {"power_plan": [["user"]]}, "revision": first["revision"]}
    assert client.put(url, json=change).status_code == 200
    mgr.sync_runtime_state_back(aid)
    after = client.get(url).json()["config"]
    assert after["power_plan"] == [["user"]]
    assert after["already_used_codes"] == ["one"]
    assert after["after_finish"] == "Exit"
    assert client.put(url, json=change).status_code == 409
    assert client.put(url + "/raw", json={"raw_yaml": "no: ["}).status_code == 400
    assert client.get(url).json()["config"] == after


def test_queue_isolates_launch_failures_and_log_access(client, monkeypatch):
    from webui.backend.configs import AccountConfig
    from webui.backend.process_guard import jobs
    from webui.backend.scheduler import scheduler

    a, b = add(client, "A"), add(client, "B")
    bad = AccountConfig(a["id"]).path
    bad.write_text("oops: [", encoding="utf-8")
    started, finish = threading.Event(), threading.Event()

    def child(args, env, cancel, timeout, control, stdout):
        assert Path(env["M7A_DATA_DIR"]).name == b["id"]
        started.set()
        assert finish.wait(4)
        stdout.write("UID: 123456789\n")
        return 0

    monkeypatch.setattr("webui.backend.scheduler.run_child", child)
    assert client.post("/api/run/start", json={}).status_code == 200
    assert started.wait(5)
    viewer = {"Authorization": "Bearer " + a["secret_key"]}
    try:
        status = client.get("/api/status", headers=viewer).json()
        assert status["scheduler"]["is_running"]
        assert status["scheduler"]["current_log_file"] is None
        assert status["scheduler"]["current_account_name"] is None
        assert "secret_key" not in status["accounts"][0]
        assert client.post("/api/run/stop", headers=viewer).status_code == 403
        log = scheduler.current["log_file"]
        assert client.get(f"/api/logs/{log}", headers=viewer).status_code == 403
        assert client.delete("/api/accounts/" + b["id"]).status_code == 409
        assert client.post(f"/api/accounts/{b['id']}/qr_login/start").status_code == 409
    finally:
        finish.set()
    wait_until(lambda: jobs.kind is None)
    assert bad.read_text(encoding="utf-8") == "oops: ["
    assert [h["status"] for h in scheduler.history] == ["success", "error"]
    assert not scheduler.get_status("admin", [])["current_log_file"]
    assert client.get("/api/accounts").json()[1]["game_uid"] == "123456789"


def test_qr_exclusion_and_parent_commit_without_poll(client, monkeypatch):
    from webui.backend.process_guard import jobs
    from webui.backend.storage import write_json

    a, b = add(client, "A"), add(client, "B")
    url = f"/api/accounts/{a['id']}/qr_login"
    other = f"/api/accounts/{b['id']}/qr_login"
    proceed = threading.Event()

    def child(args, env, cancel, timeout, control):
        assert proceed.wait(4)
        write_json(
            args[-2],
            {
                "status": "verifying",
                "game_uid": "123456789",
                "mihoyo_aid": "55555",
                "all_uids": [],
                "already_logged_in": False,
            },
        )
        return 0

    monkeypatch.setattr("webui.backend.qr_login.run_child", child)
    session = client.post(url + "/start").json()["session"]
    try:
        assert client.post("/api/run/start").status_code == 400
        assert client.post(other + "/start").status_code == 409
        assert client.delete("/api/accounts/" + a["id"]).status_code == 409
        client.post(url + "/stop?session=old")
        assert not jobs.cancel.is_set()
    finally:
        proceed.set()
    wait_until(lambda: jobs.kind is None)
    assert client.get("/api/accounts").json()[0]["is_logged_in"]
    assert client.get(url + "/status?session=" + session).json()["status"] == "success"
    assert client.post(other + "/start").status_code == 200
    wait_until(lambda: jobs.kind is None)
    assert client.get(other + "/status").json()["purged"]
    assert not client.get("/api/accounts").json()[1]["is_logged_in"]


def test_firefly_theme_replaces_hyacine(client, monkeypatch):
    from webui.backend.scheduler import SETTINGS_FILE, Scheduler
    from webui.backend.storage import read_json

    SETTINGS_FILE.unlink()
    monkeypatch.setenv("WEBUI_THEME", "hyacine")
    assert Scheduler().settings["ui_theme"] == "firefly"
    SETTINGS_FILE.write_text('{"ui_theme":"hyacine"}', encoding="utf-8")
    monkeypatch.setenv("WEBUI_THEME", "default")
    assert Scheduler().settings["ui_theme"] == "firefly"
    for value in ("hyacine", "firefly"):
        saved = client.put("/api/settings", json={"ui_theme": value})
        assert saved.json()["settings"]["ui_theme"] == "firefly"
        assert read_json(SETTINGS_FILE, {})["ui_theme"] == "firefly"
        assert client.get("/api/auth/config").json()["ui_theme"] == "firefly"
        assert client.get("/api/status").json()["ui_theme"] == "firefly"


def test_schedule_and_settings_validation(client, monkeypatch):
    from webui.backend.scheduler import scheduler

    runs = []
    monkeypatch.setattr(scheduler, "start_run", lambda: (not runs.append(1), ""))
    result = client.put("/api/settings", json={"daily_run_time": "14:30，04:00,04:00"})
    assert result.json()["settings"]["daily_run_time"] == "04:00,14:30"
    for patch in ({"daily_run_time": "24:01"}, {"check_internet_MaxRetries": 0}, {"account_timeout_minutes": -1}):
        assert client.put("/api/settings", json=patch).status_code == 400
    scheduler._shutdown.set()
    scheduler._timer_thread.join()
    scheduler.update_settings({"daily_run_enabled": True})
    for hour, minute in [(4, 0), (4, 0), (6, 30), (14, 30), (14, 30)]:
        scheduler._tick(datetime.datetime(2026, 1, 2, hour, minute))
    assert len(runs) == 2


def test_worker_timeout_exit_code_and_cancellation(service, tmp_path):
    from webui.backend.process_guard import run_child

    control = tmp_path / "control.json"
    cancel = threading.Event()

    def run(script, timeout):
        return run_child(["-c", script], dict(os.environ), cancel, timeout, control)

    assert run("raise SystemExit(17)", 5) == 17
    with pytest.raises(TimeoutError):
        run("import time;time.sleep(40)", 0.1)
    cancel.set()
    assert run("raise RuntimeError()", 5) is None


def test_invite_and_token_rotation(client):
    account = client.post("/api/accounts", json={"name": "A", "generate_invite": True}).json()
    invite = f"/api/invites/{account['invite']['code']}/claim"
    claimed = client.post(invite).json()
    assert client.post(invite).status_code == 400
    viewer = {"Authorization": "Bearer " + claimed["token"]}
    assert client.get("/api/status", headers=viewer).json()["accounts"][0]["id"] == account["id"]
    client.post(f"/api/accounts/{account['id']}/regenerate_key")
    assert client.get("/api/status", headers=viewer).status_code == 401


def test_repair_yaml_in_editor(client):
    from webui.backend.configs import AccountConfig

    aid = add(client, "A")["id"]
    path = AccountConfig(aid).path
    path.write_text("unfinished: [", encoding="utf-8")
    url = f"/api/accounts/{aid}/config"
    assert client.get(url).status_code == 400
    draft = client.get(url + "?editor=true").json()
    assert draft["parse_error"] and draft["raw_yaml"] == "unfinished: ["
    fixed = client.put(url + "/raw", json={"raw_yaml": "# kept\npower_plan: []", "revision": draft["revision"]})
    assert fixed.status_code == 200
    assert "# kept" in client.get(url).json()["raw_yaml"]
    assert client.post(url + "/reset", params={"revision": draft["revision"]}).status_code == 409


def test_restart_recovers_pending_changes(client):
    from webui.backend.account_manager import AccountManager
    from webui.backend.configs import AccountConfig, _dump_yaml_str, parse

    a, b = add(client, "A"), add(client, "B")
    files = AccountConfig(a["id"])
    files.prepare()
    cfg = parse(files.runtime.read_text(encoding="utf-8"))
    cfg["already_used_codes"] = ["code1"]
    files.runtime.write_text(_dump_yaml_str(cfg), encoding="utf-8")
    restored = AccountManager()
    assert restored.get_account_config(a["id"])["config"]["already_used_codes"] == ["code1"]
    assert restored.get_account_config(b["id"])["config"]["already_used_codes"] == []
    assert not files.snapshot.exists()


def test_scoped_stop_continues_queue(client, monkeypatch):
    from webui.backend.process_guard import jobs
    from webui.backend.scheduler import scheduler

    a = add(client, "A")
    b = add(client, "B")
    viewer = {"Authorization": "Bearer " + a["secret_key"]}
    started = threading.Event()

    def child(args, env, cancel, timeout, control, stdout):
        if Path(env["M7A_DATA_DIR"]).name == a["id"]:
            started.set()
            assert cancel.wait(3)
            return None
        assert Path(env["M7A_DATA_DIR"]).name == b["id"]
        assert not cancel.is_set()
        return 0

    monkeypatch.setattr("webui.backend.scheduler.run_child", child)
    assert client.post("/api/run/start").status_code == 200
    assert started.wait(5)
    assert client.post("/api/run/stop?run_id=stale", headers=viewer).status_code == 400
    assert client.post("/api/run/stop", headers=viewer).status_code == 200
    wait_until(lambda: jobs.kind is None)
    assert [h["status"] for h in scheduler.history] == ["success", "stopped"]


def test_profile_repairs_json_and_stale_files(isolated_data):
    from webui.backend.profiles import prepare_profile

    profile = isolated_data / "profiles/one"
    default = profile / "Default"
    (default / "Network").mkdir(parents=True)
    prefs = profile / "Local State"
    prefs.write_text("{", encoding="utf-8")
    (default / "Preferences").touch()
    (default / "Secure Preferences").write_text("{}", encoding="utf-8")
    (default / "Network/TransportSecurity").write_text("[", encoding="utf-8")
    stale = [
        "SingletonLock",
        "SingletonSocket",
        "SingletonCookie",
        "Default/LOCK",
        "a.tmp",
        "Default/.org.chromium.Chromium.x",
    ]
    for name in stale:
        (profile / name).touch()
    prepare_profile(profile)
    assert prefs.read_text(encoding="utf-8") == "{}"
    assert next(profile.glob("Local State.*.broken")).read_text(encoding="utf-8") == "{"
    assert (default / "Preferences").read_text(encoding="utf-8") == "{}"
    assert (default / "Secure Preferences").read_text(encoding="utf-8") == "{}"
    assert not (default / "Network/TransportSecurity").exists()
    assert next((default / "Network").glob("TransportSecurity.*.broken")).read_bytes() == b"["
    assert all(not (profile / name).exists() for name in stale)


def test_profile_cleanup_threshold_backup_and_isolation(isolated_data):
    from webui.backend.profiles import LOCAL_STORAGE_BACKUP, prepare_profile

    profile = isolated_data / "profiles/one"
    db = profile / "Default/Local Storage/leveldb"
    db.mkdir(parents=True)
    limit = 5 * 1024 * 1024
    sizes = {
        "big.ldb": limit + 1,
        "big.log": limit + 5,
        "keep.ldb": limit,
        "keep.log": 1,
        "MANIFEST-000001": limit + 1,
        "CURRENT": 4,
    }
    for name, size in sizes.items():
        with (db / name).open("wb") as f:
            f.truncate(size)
    other = isolated_data / "profiles/two/Default/Local Storage/leveldb/big.ldb"
    other.parent.mkdir(parents=True)
    with other.open("wb") as f:
        f.truncate(limit + 1)
    prepare_profile(profile)
    prepare_profile(profile)
    assert {f.name for f in db.iterdir()} == set(sizes) - {"big.ldb", "big.log"}
    assert other.stat().st_size == limit + 1
    with zipfile.ZipFile(profile / LOCAL_STORAGE_BACKUP) as backup:
        assert {f.filename: f.file_size for f in backup.infolist()} == sizes
        assert backup.testzip() is None
        backup.extract("big.ldb", db)
    (profile / "keep-local-storage").touch()
    prepare_profile(profile)
    assert (db / "big.ldb").stat().st_size == limit + 1


def test_busy_profile_and_backup_failure_preserve_data(isolated_data, monkeypatch):
    from types import SimpleNamespace

    from webui.backend import profiles

    profile = isolated_data / "profiles/busy"
    db = profile / "Default/Local Storage/leveldb"
    db.mkdir(parents=True)
    lock = profile / "SingletonLock"
    lock.touch()
    large = db / "large.log"
    with large.open("wb") as f:
        f.truncate(6 * 1024 * 1024)
    busy = SimpleNamespace(info={"cmdline": ["chrome", "--user-data-dir", str(profile)]})
    monkeypatch.setattr(profiles.psutil, "process_iter", lambda _: [busy])
    with pytest.raises(RuntimeError, match="仍在运行"):
        profiles.prepare_profile(profile)
    profiles.cleanup_local_storage(profile)
    assert lock.is_file() and large.is_file()
    assert not (profile / profiles.LOCAL_STORAGE_BACKUP).exists()

    def full_disk(*args):
        raise OSError("磁盘空间不足")

    monkeypatch.setattr(profiles.psutil, "process_iter", lambda _: [])
    monkeypatch.setattr(zipfile.ZipFile, "write", full_disk)
    profiles.prepare_profile(profile)
    assert large.is_file()
    assert not list(profile.glob("*.tmp"))
    assert not (profile / profiles.LOCAL_STORAGE_BACKUP).exists()


def test_runtime_cleans_after_browser_exit(isolated_data):
    from webui.backend.account_manager import account_manager
    from webui.backend.process_guard import runtime
    from webui.backend.profiles import LOCAL_STORAGE_BACKUP

    aid = account_manager.add_account("Local")["id"]
    profile = account_manager.get_profile_dir(aid)
    db = profile / "Default/Local Storage/leveldb"
    for name in ("old.log", "new.ldb"):
        with runtime(aid):
            db.mkdir(parents=True, exist_ok=True)
            with (db / name).open("wb") as f:
                f.truncate(6 * 1024 * 1024)
        assert not (db / name).exists()
        with zipfile.ZipFile(profile / LOCAL_STORAGE_BACKUP) as backup:
            assert backup.namelist() == [name]


def test_oidc_binding_uses_current_accounts(client, monkeypatch):
    from webui.backend.account_manager import account_manager
    from webui.backend.auth import resolve_oidc_context

    a, b = add(client, "A"), add(client, "B")
    monkeypatch.setenv("OIDC_ADMIN_USERNAME", "admin,maintainer")
    for account in (a, b):
        account_manager.update_account(account["id"], username="player")
    assert resolve_oidc_context("PLAYER").account_ids == [a["id"], b["id"]]
    account_manager.update_account(a["id"], username="someone")
    assert resolve_oidc_context("player").account_ids == [b["id"]]
    assert resolve_oidc_context("maintainer").role == "admin"


def test_real_child_log_and_state(client, monkeypatch):
    from webui.backend.process_guard import jobs, run_child
    from webui.backend.scheduler import scheduler

    aid = add(client, "A")["id"]

    def child(args, env, cancel, timeout, control, stdout):
        code = """
from pathlib import Path
import os
from utils import paths
assert Path(paths.config_path()).is_file()
assert Path(paths.runs_dir()).parent.name == Path(os.environ['M7A_DATA_DIR']).name
print('试运行 UID: 123456789')
raise SystemExit(12)
"""
        return run_child(["-c", code], env, cancel, timeout, control, stdout)

    monkeypatch.setattr("webui.backend.scheduler.run_child", child)
    assert client.post("/api/run/start").status_code == 200
    wait_until(lambda: jobs.kind is None)
    record = scheduler.history[0]
    assert record["account_id"] == aid and record["status"] == "error"
    content = client.get("/api/logs/" + record["log_file"]).json()["content"]
    assert "试运行 UID: 123456789" in content and "退出码：12" in content
