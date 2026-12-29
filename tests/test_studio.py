from datetime import datetime, timedelta
from pathlib import Path
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import threading

import pytest

from study_lock.studio import Studio, Conflict, make_server


@pytest.fixture
def desk(tmp_path):
    now = [datetime(2026, 12, 25, 14, 0)]
    db = Studio(tmp_path, clock=lambda: now[0])
    db.now = now
    return db


def apply(db, op, **kwargs):
    return db.change(dict(op=op, rev=db.state()["rev"], **kwargs))


def test_resume_and_finish_once_across_restarts(desk):
    s = apply(desk, "add", title="核对标注", minutes=10)
    task = s["tasks"][0]["id"]
    apply(desk, "start", id=task)
    desk.now[0] += timedelta(seconds=62)
    second = Studio(desk.root, clock=desk.clock)
    assert second.state()["timer"]["left"] == 538
    apply(second, "pause")
    desk.now[0] += timedelta(minutes=10)
    assert desk.state()["timer"]["left"] == 538
    apply(desk, "resume")
    desk.now[0] += timedelta(hours=1)
    for db in [second, desk]:
        state = db.state()
        assert not state["timer"] and state["week"][-1]["seconds"] == 600
        assert len(state["sessions"]) == 1 and not state["tasks"][0]["done"]


def test_old_tab_cannot_overwrite_or_duplicate(desk):
    msg = dict(op="add", rev=0, title="读论文", minutes=15)
    desk.change(msg)
    with pytest.raises(Conflict):
        desk.change(msg)
    assert len(desk.state()["tasks"]) == 1
    for invalid in [0, True, 200, 1.5, "5"]:
        with pytest.raises(ValueError):
            apply(desk, "add", title="读论文", minutes=invalid)


def test_plan_import_export_uses_workflow_not_summary(desk):
    md = Path("examples/demo-workspace/study-plans/daily/2026-07-28.md").read_text("utf-8")
    s = apply(desk, "import", text=md)
    assert len(s["tasks"]) == 5
    with pytest.raises(ValueError):
        apply(desk, "import", text=md)
    with pytest.raises(ValueError):
        apply(desk, "import", text="# 2026-07-28\n## 任务\n- [ ] 任务\n- [ ] ")
    assert desk.state()["tasks"] == s["tasks"]


def test_rollover_carries_unfinished_only_and_splits_time(desk):
    desk.now[0] = datetime(2026, 12, 25, 23, 59)
    task = apply(desk, "add", title="测试计划", minutes=5)["tasks"][0]
    apply(desk, "start", id=task["id"])
    desk.now[0] += timedelta(minutes=2)
    s = desk.state()
    assert [d["seconds"] for d in s["week"][-2:]] == [60, 60]
    assert s["timer"]["left"] == 180
    apply(desk, "finish")
    apply(desk, "carry")
    assert len(desk.state()["tasks"]) == 1
    with pytest.raises(ValueError):
        apply(desk, "carry")
    assert desk.state()["week"][-1]["seconds"] == 60


def test_everyday_edits_and_active_task_protection(desk):
    task = apply(desk, "add", title="初稿", minutes=20)["tasks"][0]
    uid = task["id"]
    apply(desk, "edit", id=uid, title="校对", minutes=30)
    apply(desk, "start", id=uid)
    for op in ["delete", "toggle", "start"]:
        with pytest.raises(ValueError):
            apply(desk, op, id=uid)
    desk.now[0] += timedelta(seconds=95)
    apply(desk, "finish")
    apply(desk, "toggle", id=uid)
    s = apply(desk, "note", text="明天复查")
    assert s["note"] == "明天复查" and s["week"][-1]["done"] == 1
    apply(desk, "delete", id=uid)
    assert desk.state()["sessions"][0]["title"] == "校对"


def test_browser_api_is_local_and_requires_session(desk):
    server = make_server(desk, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = "http://127.0.0.1:%d" % server.server_port

        def call(token="", origin=url, host=None):
            headers = {"Content-Type": "application/json", "X-Study-Token": token, "Origin": origin}
            if host:
                headers["Host"] = host
            with urlopen(Request(url + "/api", b'{"op":"state"}', headers)) as r:
                return json.load(r)

        for args in [
            (),
            (server.token, "https://external.invalid"),
            (server.token, url, "external.invalid"),
        ]:
            with pytest.raises(HTTPError) as e:
                call(*args)
            assert e.value.code == 403
        assert call(server.token)["tasks"] == []
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_history_retains_completed_plan_and_note_for_seven_days(desk):
    s = apply(desk, "import", text="- [x] 读第一节（10 分钟）（35 分钟）")
    assert s["tasks"][0]["title"] == "读第一节（10 分钟）"
    apply(desk, "note", text="留意图 2")
    desk.now[0] += timedelta(days=6)
    first = desk.state()["week"][0]
    assert first["planned"] == 35 and first["note"] == "留意图 2"
    assert first["tasks"][0]["done"]
    desk.now[0] += timedelta(days=1)
    assert all(not d["tasks"] and not d["note"] for d in desk.state()["week"])


def test_cross_day_session_records_only_its_daily_share(desk):
    desk.now[0] = datetime(2026, 12, 25, 23, 59, 30)
    task = apply(desk, "add", title="记录数据", minutes=2)["tasks"][0]
    apply(desk, "start", id=task["id"])
    desk.now[0] += timedelta(seconds=55)
    apply(desk, "pause")
    apply(desk, "resume")
    desk.now[0] += timedelta(minutes=2)
    days = desk.state()["week"][-2:]
    assert [[s["seconds"] for s in d["sessions"]] for d in days] == [[30], [90]]


def test_old_editor_cannot_delete_newer_version(desk):
    s = apply(desk, "add", title="读实验文档", minutes=15)
    uid = s["tasks"][0]["id"]
    apply(desk, "edit", id=uid, title="第二版", minutes=20)
    with pytest.raises(Conflict):
        desk.change(dict(op="delete", id=uid, rev=s["rev"]))
    assert desk.state()["tasks"][0]["title"] == "第二版"


def test_import_same_title_within_exported_file(desk):
    s = apply(desk, "import", text="- [x] 阅读（15 分钟）\n- [ ] 阅读（50 分钟）")
    assert [t["minutes"] for t in s["tasks"]] == [15, 50]
    with pytest.raises(ValueError):
        apply(desk, "import", text="- [ ] 第一项\n- [ ] 阅读")
    assert desk.state()["tasks"] == s["tasks"]
