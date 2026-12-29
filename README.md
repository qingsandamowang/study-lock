# Study Lock · 本地学习工作台

把一份 Markdown 计划变成可以逐项计时的清单。今天没做完的任务可以接到明天，周末可以回看每天的计划、专注记录和复盘。借助 Codex Agent 开发和测试，使用 Python、SQLite 和原生浏览器界面。

![学习工作台，显示示例计划、专注计时和七天趋势](docs/studio.png)

## 先试用，再开始自己的计划

下载仓库并解压，在根目录运行。工作台只需 Python 3.11+ 和本机浏览器，无需安装额外依赖。

```powershell
python examples/studio_demo.py
```

演示使用独立临时目录和模拟的七天记录。点「暂停」，刷新后继续，再打开「学习周报」逐日展开，检查投入时间和完成情况。正常退出时清除演示数据库。[查看周报截图](docs/review.png)

按 Ctrl+C 结束服务。日常使用运行下面的命令。

```powershell
python studio.py
```

- **计划**　手动添加任务或导入旧版计划、Markdown 清单，如 `- [ ] 复查 3 张漏检图（15 分钟）`。导入不修改源文件，不打开链接。与今天已有任务重名时整批退回。
- **专注**　每轮 1–180 分钟。暂停不计时，提前结束保留已计时间。完成任务需主动勾选。计时期间关闭网页、退出服务或休眠，时间仍按本地时钟流逝，最多计到本轮结束。离开前可先暂停。
- **复盘**　支持接续昨天未完成的任务。近七天可查看每日任务、计时明细和已保存的笔记。支持导出当日 Markdown 清单、七日统计 CSV 和含笔记的 TXT。分享前请检查导出内容。
- **存储**　默认保存到用户主目录的 `.study-lock/studio.sqlite3`，可用 `--workspace` 指定独立目录。数据不加密。备份前先退出服务。浏览器仅连接本机 127.0.0.1，工作台不启用应用或网站限制，不自动接管旧版的计划和状态文件。

## 怎样验证计时可靠

| 场景 | 处理和检验 |
|---|---|
| 刷新或重启 | 保存计时起点和剩余秒数，恢复时按时钟补算，已结束的记录只写入一次 |
| 两个页面编辑同一份计划 | SQLite 事务串行写入，旧版本提交返回 409，避免静默覆盖 |
| 跨午夜暂停、恢复 | 按本地自然日分别累计。例如 23:59:30 开始的两分钟，前一天计 30 秒，第二天计 90 秒 |
| 导入中途遇到错误 | 整批回滚，保留原清单。时长只从清单行末解析，保留标题中已有的时长 |

见 [服务端测试](tests/test_studio.py) 和 [浏览器操作测试](tests/studio_browser.cjs)。后者为可选项，需在 Node.js 环境中安装 Playwright 和 Chromium，执行 `node tests/studio_browser.cjs`。测试使用临时数据库。

## Windows 桌面工具和原有规则

- 解析每日目标、执行清单、允许的应用/域名和学习记录路径。
- 展示资料按钮、学习计时、复盘与计划编辑界面。
- 通过本地代理和进程守卫实现可选限制；默认 UI 使用提醒模式。
- 检查当天日期、任务勾选状态和真实学习笔记，决定是否解锁；兼容旧版纯文本记录。
- 提供等待 60 秒并输入确认短语的紧急恢复，保存事件日志。
- 只读 `doctor` 预检计划、日期、路径、资源和规则；浏览器检查可选。
- 按日期范围聚合学习进度、分钟和打卡，导出 JSON、CSV 与离线 HTML。
- 守护故障降级 SAFE_CONFIG 并清理资源，状态/进度原子替换；受控浏览器用 PID 与创建时间核验归属。

## 安装与安全演示

需要 Windows、Python 3.11+ 和 Tkinter。以下命令在仓库根目录运行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e . pytest
python -m pytest -q -p no:cacheprovider --basetemp "$env:TEMP/study-lock-check-$([guid]::NewGuid().ToString('N'))"
python -m study_lock.cli doctor --workspace examples/demo-workspace --plan examples/demo-workspace/study-plans/daily/2026-07-28.md --date 2026-07-28
python -m study_lock.cli simulate --workspace examples/demo-workspace --plan examples/demo-workspace/study-plans/daily/2026-07-28.md --date 2026-07-28
```

示例日期是固定测试日期；示例资料和记录全部为通用演示文本。模拟模式只记录规则判断，不结束进程。查看演示界面：

```powershell
python -m study_lock.cli ui --mode simulate --workspace examples/demo-workspace --plan examples/demo-workspace/study-plans/daily/2026-07-28.md --date 2026-07-28
```

日常使用时，将示例计划复制到自己的工作区 `study-plans/daily/YYYY-MM-DD.md`，同步标题日期、记录路径和白名单。推荐从 `--mode reminder` 提醒模式开始。

## 统计导出

```powershell
python -m study_lock.cli stats --workspace examples/demo-workspace --from 2026-07-28 --to 2026-07-30 --out reports/demo
python examples/generate_sample_report.py
```

`stats` 只读源数据，写出 `summary.json`、`daily.csv`、`report.html`。分钟分为显式标签中的计划时长、已完成任务的时长估算、计时器实际记录秒数换算值；旧记录没有计时字段时为 0。缺失/损坏数据会保留在问题列表中。CSV 处理引号和公式前缀，HTML 转义文本。

查看 [合成示例报告](examples/sample-report/report.html)：数值是公开演示用的虚构进度，不是个人活动记录。字段定义、故障机制、兼容性和回归路线见 [学习与验证说明](LEARNING-GUIDE.md)。

## 强制模式与边界

`ui --mode enforce` 会启动网站代理及进程守卫，可能结束白名单外的普通用户进程；应先保存其他应用的工作，确认规则和恢复流程。系统进程、Python、工具自身等受保护。

解锁要求当天计划的任务全部勾选，且指定学习记录有真实内容；未填写模板、预填任务与注释不能通过。“今天完成了什么”和旧版“今日完成”都能识别；旧版纯文本笔记继续兼容。紧急恢复需要完整等待 60 秒并输入 `I ACCEPT RECOVERY`；取消或输入错误后可以重新请求。守护故障时进入 SAFE_CONFIG，界面提示错误并允许关闭。这是增加分心成本的个人工具，不能保证无法绕过。

自动化测试覆盖解析、代理规则、进程检查、状态流转、恢复、界面辅助和集成流程。测试通过不代表在所有 Windows 环境完成强制模式验收；本仓库不包含个人浏览器资料、推送令牌、实际学习记录或本机运行状态。

## 仓库结构

```text
src/study_lock/          解析、控制、代理、界面等模块
tests/                  自动化测试，使用通用演示工作区
examples/demo-workspace/ 可运行的示例计划与资料
launcher.py             提醒模式启动入口，默认使用仓库父目录作为工作区
```

如需开机启动，可按自己的解释器路径调用 `python -m study_lock.cli startup install --launcher ./launcher.py`；这一步由使用者主动执行。原始本机快捷方式安装器及论文资料生成脚本不在公开包中。

[内容包格式](CONTENT-COCKPIT.md) · [界面使用说明](USAGE-A-PLUS.md) · [学习与验证说明](LEARNING-GUIDE.md) · [来源与归属](THIRD_PARTY_NOTICES.md)
