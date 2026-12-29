"""Isolated demo with a synthetic week. All data lives in a temporary directory."""

import argparse
from datetime import datetime, timedelta
from pathlib import Path
import sys
import tempfile
import time
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from study_lock.studio import Studio, make_server


def seed(root):
    now = [datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)]
    today = now[0]
    desk = Studio(root, clock=lambda: now[0])

    def change(op, **fields):
        return desk.change(dict(op=op, rev=desk.state()["rev"], **fields))

    def task(title, minutes, seconds=None):
        item = change("add", title=title, minutes=minutes)["tasks"][-1]
        if seconds == 0:
            return
        change("start", id=item["id"])
        now[0] += timedelta(seconds=minutes * 60 if seconds is None else seconds)
        if seconds is None:
            change("toggle", id=item["id"])

    for back, minutes in enumerate([65, 90, 40, 85, 55, 35], 1):
        now[0] = today - timedelta(days=back)
        task("双目视差与深度换算", minutes - 15)
        task("整理实验笔记", 15)
        change("note", text="对比近景与远景的深度误差，下一步检查无效视差。")
    now[0] = today
    task("阅读双目匹配实验记录", 25)
    task("核对气孔缺陷的漏检样本", 20)
    task("对比两组视差图的边缘细节", 35, 12 * 60 + 18)
    task("为跨日计时补充回归测试", 20, 0)
    task("整理本周实验结论", 15, 0)
    change("note", text="先看漏检样本，再比较两档阈值。\n明天重点检查远景的深度误差。")
    start = time.monotonic()
    desk.clock = lambda: now[0] + timedelta(seconds=time.monotonic() - start)
    desk.demo = True
    return desk


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as root, make_server(seed(root), args.port) as server:
        url = "http://" + server.host
        print(f"Study Lock Studio | DEMO   {url}   (Ctrl+C to stop)", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
