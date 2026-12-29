"""Local-only study planner. SQLite serializes timer settlement across tabs and restarts."""

from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import webbrowser

from .plan_parser import parse_plan
from .timer import parse_stage_duration


class Conflict(Exception):
    """Client submitted a revision that has already been changed."""


def clean(value, limit=100):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > limit
        or not value.replace("\u3000", " ").isprintable()
    ):
        raise ValueError(f"请输入 1–{limit} 个可见字符")
    return value.strip()


def new_task(title, minutes, done=False):
    if type(minutes) is not int or not 1 <= minutes <= 180:
        raise ValueError("时长应为 1–180 分钟的整数")
    return dict(id=secrets.token_hex(8), title=clean(title), minutes=minutes, done=done)


def read_tasks(text):
    """Read the existing plan format, or a plain Markdown checklist. Never open linked resources."""
    if not isinstance(text, str) or len(text) > 64000:
        raise ValueError("请选择小于 64,000 字符的 Markdown 计划")
    legacy = re.search(r"(?m)^##\s+允许的应用\s*$", text)
    if legacy:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "plan.md"
            path.write_text(text, encoding="utf-8")
            try:
                plan = parse_plan(path)
            except ValueError:
                raise ValueError("计划格式有误，请检查任务、日期和学习记录字段") from None
            items = [(t.label, t.completed) for t in plan.workflow or plan.tasks]
    else:
        items = []
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            m = re.fullmatch(r"\s*[-*]\s+\[([ xX])\]\s+(.+)", line)
            if not m:
                raise ValueError("请使用 Markdown 清单格式，如 - [ ] 读论文（25 分钟）")
            items.append((m[2], m[1] != " "))
    if not items or len(items) > 200:
        raise ValueError("一次可导入 1–200 个任务")
    tasks = []
    for label, done in items:
        title = clean(label, 130)
        match = re.search(r"[（(]\s*(\d+)\s*(分钟|minutes?)\s*[）)]$", title, re.I)
        if match:
            tasks.append(new_task(title[: match.start()], int(match[1]), done))
        else:
            tasks.append(new_task(title, parse_stage_duration(title) // 60 if legacy else 25, done))
    return tasks


def fresh():
    return dict(tasks=[], note="", seconds=0, sessions=[], imported=[])


class Studio:
    def __init__(self, root, clock=datetime.now):
        self.root, self.clock = Path(root), clock
        self.root.mkdir(exist_ok=True, parents=True)
        self.file = self.root / "studio.sqlite3"
        with closing(sqlite3.connect(self.file)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS records (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            db.execute(
                "INSERT OR IGNORE INTO records VALUES ('meta', ?)",
                (json.dumps(dict(rev=0, timer=None)),),
            )

    @contextmanager
    def _transaction(self):
        with closing(sqlite3.connect(self.file, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            cache = {}

            def get(key):
                if key not in cache:
                    row = db.execute("SELECT value FROM records WHERE key=?", (key,)).fetchone()
                    cache[key] = json.loads(row[0]) if row else fresh()
                return cache[key]

            meta = get("meta")
            old = meta["rev"]
            yield get, meta
            if old != meta["rev"]:
                db.executemany(
                    "INSERT OR REPLACE INTO records VALUES (?,?)",
                    [(key, json.dumps(value, ensure_ascii=False)) for key, value in cache.items()],
                )

    @staticmethod
    def _settle(get, meta, now, action=None):
        timer = meta["timer"]
        if not timer:
            return
        if not timer["since"] and action is None:
            return
        if timer["since"]:
            start = datetime.fromisoformat(timer["since"])
            end = min(now, start + timedelta(seconds=timer["left"]))
            if end < start:
                raise ValueError("系统时间早于计时起点，请先校准时钟")
            if action is None and (end - start).total_seconds() < timer["left"]:
                return
            while start < end:
                stop = min(
                    end, datetime.combine(start.date() + timedelta(days=1), datetime.min.time())
                )
                seconds = int((stop - start).total_seconds())
                day = get(start.date().isoformat())
                day["seconds"] += seconds
                timer["left"] -= seconds
                parts = timer.setdefault("parts", {})
                stamp = start.date().isoformat()
                parts[stamp] = parts.get(stamp, 0) + seconds
                start = stop
            timer["since"] = None
        if not timer["left"] or action == "finish":
            for stamp, seconds in timer.get("parts", {}).items():
                get(stamp)["sessions"].append(
                    dict(title=timer["title"], seconds=seconds, complete=timer["left"] == 0)
                )
            meta["timer"] = None
        if action is None:
            meta["rev"] += 1

    def state(self):
        return self.change({"op": "state"})

    def change(self, msg):
        if not isinstance(msg, dict) or not isinstance(msg.get("op"), str):
            raise ValueError("请求格式无效")
        op = msg["op"]
        with self._transaction() as (get, meta):
            now = self.clock().replace(microsecond=0)
            today = now.date()
            key = today.isoformat()
            day = get(key)
            self._settle(get, meta, now)
            if op != "state":
                if (
                    type(msg.get("rev")) is not int
                    or msg["rev"] != meta["rev"]
                    or msg.get("day", key) != key
                ):
                    raise Conflict("日期或数据已更新，请刷新后重试")
                self._apply(op, msg, get, meta, day, now)
                meta["rev"] += 1
            timer = meta["timer"]
            live = {}
            if timer and timer["since"]:
                timer = timer.copy()
                start = datetime.fromisoformat(timer["since"])
                timer["left"] -= int((now - start).total_seconds())
                while start < now:
                    stop = min(
                        now, datetime.combine(start.date() + timedelta(days=1), datetime.min.time())
                    )
                    live[start.date().isoformat()] = int((stop - start).total_seconds())
                    start = stop
            week = []
            for offset in range(6, -1, -1):
                stamp = (today - timedelta(days=offset)).isoformat()
                v = get(stamp)
                week.append(
                    dict(
                        day=stamp,
                        seconds=v["seconds"] + live.get(stamp, 0),
                        planned=sum(t["minutes"] for t in v["tasks"]),
                        tasks=v["tasks"],
                        note=v["note"],
                        sessions=v["sessions"],
                        done=sum(t["done"] for t in v["tasks"]),
                        total=len(v["tasks"]),
                    )
                )
            return dict(
                day=key,
                demo=getattr(self, "demo", False),
                rev=meta["rev"],
                timer=timer,
                week=week,
                tasks=day["tasks"],
                note=day["note"],
                sessions=day["sessions"],
                carry=len(self._carry(get, today, day)),
            )

    def _carry(self, get, today, day):
        yesterday = get((today - timedelta(days=1)).isoformat())
        return [t for t in yesterday["tasks"] if not t["done"] and t["id"] not in day["imported"]]

    def _apply(self, op, msg, get, meta, day, now):
        tasks = day["tasks"]
        timer = meta["timer"]
        if op in ("toggle", "delete", "start", "edit"):
            task = next((t for t in tasks if t["id"] == msg.get("id")), None)
            if not task:
                raise ValueError("任务不存在")
            if timer and timer["id"] == task["id"]:
                raise ValueError("请先结束当前专注")
            if op == "edit":
                updated = new_task(msg.get("title"), msg.get("minutes"))
                task.update(title=updated["title"], minutes=updated["minutes"])
            elif op == "toggle":
                task["done"] = not task["done"]
            elif op == "delete":
                tasks.remove(task)
            else:
                if timer or task["done"]:
                    raise ValueError("请先结束当前专注，或选择未完成任务")
                meta["timer"] = dict(**task, since=now.isoformat(), left=task["minutes"] * 60)
        elif op in ("pause", "resume", "finish"):
            if not timer:
                raise ValueError("没有进行中的专注")
            if op == "resume":
                if timer["since"]:
                    raise ValueError("正在计时")
                timer["since"] = now.isoformat()
            else:
                if op == "pause" and not timer["since"]:
                    raise ValueError("计时已暂停")
                self._settle(get, meta, now, op)
        elif op == "note":
            note = msg.get("text")
            if not isinstance(note, str) or len(note) > 5000:
                raise ValueError("复盘限 5,000 字")
            day["note"] = note
        elif op == "add":
            tasks.append(new_task(msg.get("title"), msg.get("minutes")))
        elif op == "import":
            incoming = read_tasks(msg.get("text"))
            known = {t["title"] for t in tasks}
            for task in incoming:
                if task["title"] not in known:
                    tasks.append(task)
                else:
                    raise ValueError("有同名任务，未导入，请检查清单")
        elif op == "carry":
            pending = self._carry(get, now.date(), day)
            if not pending:
                raise ValueError("没有可接续的任务")
            for task in pending:
                tasks.append(new_task(task["title"], task["minutes"]))
                day["imported"].append(task["id"])
        else:
            raise ValueError("未知操作")
        if len(tasks) > 200:
            raise ValueError("每日最多 200 项任务")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, obj, kind="application/json"):
        data = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; style-src 'self' 'unsafe-inline'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self._send(403, {})
        files = {
            "/": ("index.html", "text/html"),
            "/studio.js": ("studio.js", "text/javascript"),
            "/studio.css": ("studio.css", "text/css"),
            "/ridge.svg": ("ridge.svg", "image/svg+xml"),
        }
        if self.path not in files:
            return self._send(404, {})
        name, kind = files[self.path]
        data = (Path(__file__).parent / "web" / name).read_bytes()
        self._send(200, data.replace(b"__TOKEN__", self.server.token.encode()), kind)

    def do_POST(self):
        if (
            self.path != "/api"
            or self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != "http://" + self.server.host
            or self.headers.get("X-Study-Token") != self.server.token
        ):
            return self._send(403, {})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 300000 or self.headers.get_content_type() != "application/json":
                raise ValueError("请求格式或大小无效")
            data = json.loads(self.rfile.read(size))
            self._send(200, self.server.desk.change(data))
        except Conflict as e:
            self._send(409, {"error": str(e)})
        except (ValueError, RecursionError) as e:
            self._send(400, {"error": str(e)})
        except (OSError, sqlite3.Error):
            self._send(503, {"error": "无法读写本地数据，请检查磁盘空间和访问权限"})


def make_server(desk, port=0):
    s = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    s.token = secrets.token_urlsafe(24)
    s.host = f"127.0.0.1:{s.server_port}"
    s.desk = desk
    return s


def serve(root, port=0, open_browser=True):
    with make_server(Studio(root), port) as server:
        url = "http://" + server.host
        print(f"Study Lock Studio   {url}   (Ctrl+C to stop)", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
