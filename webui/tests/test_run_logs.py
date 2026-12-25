import json

import pytest


def test_history_upgrade_and_rotation(isolated_data, monkeypatch):
    from fastapi.testclient import TestClient

    logs = isolated_data / "logs"
    logs.mkdir(parents=True)
    history = [
        {"log_file": f"20261101_010101_{i:06d}_alice.log", "status": "success"} for i in range(99, -1, -1)
    ]
    for item in history:
        (logs / item["log_file"]).touch()
    history_file = isolated_data / "run_history.json"
    history_file.write_text(json.dumps(history), encoding="utf-8")
    for name in ("20251001_080000_alice.log", "net_fail_12345.log", "manual.log"):
        (logs / name).touch()

    from webui.main import app, scheduler

    with TestClient(app, headers={"Authorization": "Bearer test-admin"}) as client:
        assert client.get("/api/history").json() == history[:80]
        assert json.loads(history_file.read_text()) == history[:80]
        assert {p.name for p in logs.iterdir()} == {"manual.log", *(h["log_file"] for h in history[:80])}

        def fail_write(*args):
            raise OSError("disk full")

        with scheduler._lock:
            old = logs / history[79]["log_file"]
            scheduler.history.insert(0, {"log_file": "next.log"})
            with monkeypatch.context() as patch:
                patch.setattr("webui.backend.scheduler.write_json", fail_write)
                with pytest.raises(OSError):
                    scheduler._save_history_unlocked()
            assert old.exists()
            scheduler._save_history_unlocked()
            assert not old.exists()
            assert len(scheduler.history) == 80


def test_log_tail_filters_before_limiting_and_downloads_original(client, isolated_data):
    logs = isolated_data / "logs"
    logs.mkdir(exist_ok=True)
    url = "/api/logs/test.log"
    first = "12:01:02 | INFO | 正文提及 DEBUG\n"
    debug = "2026-11-01 12:01:03,023 | \x1b[94mDEBUG\x1b[0m | 调试内容\n"
    last = "[12:01:04] | WARN | 警告\n"
    raw = (first + debug * 8000 + last).encode()
    (logs / "test.log").write_bytes(raw)

    plain = client.get(url).json()
    assert plain["content"] == first + last
    assert plain["next_offset"] == len(raw) and not plain["truncated"]
    full = client.get(url, params={"include_debug": True, "offset": -1}).json()
    assert full["truncated"] and len(full["content"].encode()) <= 256 * 1024
    assert "调试内容" in full["content"] and "\x1b" not in full["content"]
    assert full["content"].endswith(last) and first not in full["content"]
    assert client.get(url + "/download").content == raw
    assert client.get(url, params={"max_bytes": 256 * 1024 + 1}).status_code == 422


@pytest.mark.parametrize("include_debug", [False, True])
def test_visible_log_byte_limit(client, isolated_data, include_debug):
    logs = isolated_data / "logs"
    logs.mkdir(exist_ok=True)
    line = "12:01:03 | INFO | 任务完成\n".encode()
    limit = 256 * 1024
    (logs / "test.log").write_bytes(line * 12000)
    data = client.get("/api/logs/test.log", params={"include_debug": include_debug}).json()
    assert data["content"].encode() == line * (limit // len(line))
    assert data["truncated"]
    assert data["next_offset"] == len(line) * 12000


def test_running_log_advances_past_debug_and_holds_partial_lines(client, isolated_data, monkeypatch):
    from webui.backend.scheduler import scheduler

    path = isolated_data / "logs/live.log"
    path.parent.mkdir(exist_ok=True)
    monkeypatch.setattr(scheduler, "current", {"log_file": path.name})
    url = "/api/logs/live.log"
    raw = b"00:00:00 | DEBUG | hidden\r\n"
    path.write_bytes(raw + b"00:00:01 | DE")
    initial = client.get(url).json()
    assert initial["content"] == "" and initial["next_offset"] == len(raw)
    with path.open("ab") as stream:
        stream.write(b"BUG | hidden too\n" + "完成".encode()[:4])
    second = client.get(url, params={"offset": initial["next_offset"]}).json()
    assert second["content"] == "" and second["next_offset"] == path.stat().st_size - 4
    with path.open("ab") as stream:
        stream.write("完成".encode()[4:] + b"\n")
    final = client.get(url, params={"offset": second["next_offset"]}).json()
    assert final["content"] == "完成\n" and final["next_offset"] == path.stat().st_size


def test_oversized_line_does_not_block_live_preview(client, isolated_data, monkeypatch):
    from webui.backend.scheduler import scheduler

    path = isolated_data / "logs/long.log"
    path.parent.mkdir(exist_ok=True)
    monkeypatch.setattr(scheduler, "current", {"log_file": path.name})
    path.write_bytes(("12:00:00 | DEBUG | " + "超长" * 60000 + "结束\n").encode())
    plain = client.get("/api/logs/long.log").json()
    assert not plain["content"] and plain["next_offset"] == path.stat().st_size
    full = client.get("/api/logs/long.log?include_debug=true").json()
    assert full["next_offset"] == path.stat().st_size and full["truncated"]
    assert full["content"].endswith("结束\n") and "\ufffd" not in full["content"]
    assert len(full["content"].encode()) <= 256 * 1024
