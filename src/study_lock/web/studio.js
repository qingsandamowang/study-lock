"use strict";
const $ = (id) => document.getElementById(id);
const icons = {
  play: "M7 4l13 8-13 8z",
  pause: "M8 5v14M16 5v14",
  stop: "M5 5h14v14H5Z",
  plus: "M12 5v14M5 12h14",
  close: "M5 5l14 14M19 5 5 19",
  check: "m5 12 4 4 10-10",
  import: "M4 14v5h16v-5M12 15V3m-5 5 5-5 5 5",
  download: "M4 15v5h16v-5M12 3v13m-5-5 5 5 5-5",
  edit: "m5 15 11-11 4 4-11 11-5 1zm9-9 4 4",
  lock: "M6 10h12v10H6ZM8 10V7a4 4 0 0 1 8 0v3",
  leaf: "M5 19C0 8 12 5 21 3c0 11-3 19-16 16zm-2 3 12-12",
};
function svg(key, size = 17) {
  return (
    '<svg aria-hidden="true" width="' +
    size +
    '" height="' +
    size +
    '" viewBox="0 0 24 24" fill="' +
    (key === "play" ? "currentColor" : "none") +
    '" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    icons[key] +
    '"/></svg>'
  );
}
document
  .querySelectorAll("[data-icon]")
  .forEach((el) =>
    el.insertAdjacentHTML("afterbegin", svg(el.dataset.icon, el.dataset.icon === "leaf" ? 35 : 17)),
  );
const token = document.querySelector("meta[name=session]").content;
let data,
  mode,
  editId,
  dirty = false,
  busy = false,
  received = 0,
  toastTimer,
  noteDay,
  modalRev;
function toast(text) {
  clearTimeout(toastTimer);
  $("toast").textContent = text;
  $("toast").hidden = false;
  toastTimer = setTimeout(() => ($("toast").hidden = true), 3800);
}
function element(tag, cls = "", text = "") {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
}
function control(icon, label, cls, handler) {
  const b = element("button", cls);
  b.setAttribute("aria-label", label);
  b.title = label;
  if (icon) b.innerHTML = svg(icon);
  b.onclick = handler;
  return b;
}
function dateLabel(day) {
  return new Date(day + "T12:00:00").toLocaleDateString("zh-CN", {
    month: "long",
    day: "numeric",
    weekday: "long",
  });
}
function duration(s) {
  return s < 60 ? s + " 秒" : Math.floor(s / 60) + " 分钟" + (s % 60 ? " " + (s % 60) + " 秒" : "");
}
function route() {
  const review = location.hash === "#review";
  $("review").hidden = !review;
  $("today").hidden = review;
  $("heading").textContent = review ? "学习周报" : "今日计划";
  document
    .querySelectorAll("nav a")
    .forEach((a) => a.classList.toggle("on", a.hash === (review ? "#review" : "#today")));
}
window.onhashchange = route;
route();

async function request(op, fields = {}) {
  const response = await fetch("/api", {
    method: "POST",
    headers: { "X-Study-Token": token, "Content-Type": "application/json" },
    body: JSON.stringify({ op, rev: data?.rev, day: data?.day, ...fields }),
  });
  const d = await response.json();
  if (!response.ok) throw new Error(d.error || "连接已失效，请刷新页面");
  return d;
}
async function sync(op = "state", fields = {}, success = "") {
  if (busy) return;
  busy = true;
  try {
    const next = await request(op, fields);
    const changed = !data || next.rev !== data.rev || next.day !== data.day;
    if (data?.timer && !next.timer && op === "state") toast("本轮专注已结束，请核对任务完成情况");
    if (op === "note") {
      originalNote = next.note;
      dirty = $("note").value !== fields.text;
      if (dirty) success = "已保存上一版，还有新编辑待保存";
    }
    data = next;
    received = performance.now();
    if (op !== "state") $("modal").close();
    if (changed) render();
    else renderStats();
    tick();
    if (success) toast(success);
    return true;
  } catch (error) {
    const msg = error instanceof TypeError ? "本机服务未连接，请重新启动工作台" : error.message;
    if ($("modal").open) $("formError").textContent = msg;
    else toast(msg);
    if (op !== "state") setTimeout(() => sync(), 0);
    return false;
  } finally {
    busy = false;
  }
}
function chart(el, week) {
  el.replaceChildren();
  const max = Math.max(60, ...week.map((d) => d.seconds));
  for (const day of week) {
    const col = element("div", "column"),
      track = element("div", "track"),
      bar = element("i");
    col.title = day.day + " · " + duration(day.seconds);
    bar.style.height = day.seconds ? Math.max(4, (100 * day.seconds) / max) + "%" : "0%";
    track.append(bar);
    col.append(
      element("b", "", day.seconds > 0 && day.seconds < 60 ? "<1" : Math.floor(day.seconds / 60)),
      track,
      element("span", "", dateLabel(day.day).slice(-1)),
    );
    el.append(col);
  }
}
function entry(el, l, r) {
  const row = element("div", "line entry");
  row.append(element("span", "", l), element("span", "", r));
  el.append(row);
}
function renderStats() {
  const w = data.week,
    sum = (k) => w.reduce((a, b) => a + b[k], 0);
  const minutes = Math.floor(sum("seconds") / 60);
  $("sum").replaceChildren(element("b", "", minutes), " 分钟");
  $("range").textContent =
    w[0].day.slice(5).replace("-", "/") + " — " + data.day.slice(5).replace("-", "/");
  $("metrics").replaceChildren();
  for (const [label, n] of [
    ["专注分钟", minutes],
    ["完成任务", sum("done") + " / " + sum("total")],
    ["活跃天数", w.filter((d) => d.seconds || d.done).length],
  ]) {
    const m = element("div", "", label);
    m.append(element("b", "", n));
    $("metrics").append(m);
  }
  chart($("chart"), w);
  chart($("bigchart"), w);
  const open = new Set([...$("days").querySelectorAll("details[open]")].map((el) => el.id));
  $("days").replaceChildren();
  for (const d of [...w].reverse()) {
    const row = element("details");
    row.id = "day-" + d.day;
    row.open = open.has(row.id);
    const title = element("summary", "", dateLabel(d.day));
    title.append(element("span", "", d.done + " / " + d.total + " 项　" + duration(d.seconds)));
    row.append(title, element("div", "journal", journal(d)));
    $("days").append(row);
  }
}
function journal(d) {
  return [
    "计划 " + d.planned + " 分钟　已专注 " + duration(d.seconds),
    ...d.tasks.map((t) => (t.done ? "✓ " : "○ ") + t.title + " · " + t.minutes + " 分钟"),
    ...d.sessions.map((s) => "已记录　" + s.title + " · " + duration(s.seconds)),
    "复盘　" + (d.note || "暂无记录"),
  ].join("\n");
}
function render() {
  $("date").textContent = (data.demo ? "演示数据　·　" : "") + dateLabel(data.day);
  const t = data.timer,
    tasks = data.tasks,
    next = tasks.find((x) => !x.done);
  const done = tasks.filter((x) => x.done).length;
  $("count").textContent = done + " / " + tasks.length;
  $("phase").textContent = t
    ? t.since
      ? "专注进行中"
      : "已暂停"
    : next
      ? "下一项任务"
      : tasks.length
        ? "计划已完成"
        : "准备专注";
  $("active").textContent =
    t?.title || next?.title || (tasks.length ? "今天的任务都完成了" : "今天想完成什么？");
  $("active").title = $("active").textContent;
  $("go").innerHTML =
    svg(t ? (t.since ? "pause" : "play") : next ? "play" : "plus") +
    (t ? (t.since ? "暂停" : "继续专注") : next ? "开始专注" : "添加任务");
  $("stop").hidden = !t;
  $("extra").textContent = t
    ? "本轮 " + t.minutes + " 分钟"
    : next
      ? "剩余 " + (tasks.length - done) + " 项"
      : "";
  $("go").onclick = () =>
    t ? sync(t.since ? "pause" : "resume") : next ? sync("start", { id: next.id }) : modal("add");
  $("tasks").replaceChildren();
  $("empty").hidden = !!tasks.length;
  for (const task of tasks) {
    const selected = t?.id === task.id;
    const row = element("div", "task"),
      suffix = task.done ? " done" : "";
    const check = control(
      task.done ? "check" : "",
      task.done ? "取消完成 " + task.title : "完成 " + task.title,
      "tick" + suffix,
      () => sync("toggle", { id: task.id }),
    );
    if (!task.done) check.replaceChildren();
    check.disabled = selected;
    const name = element("button", "taskTitle" + suffix);
    name.append(
      element("span", "", task.title),
      element(
        "small",
        selected ? "now" : "",
        task.minutes + " 分钟" + (selected ? (t.since ? " · 正在专注" : " · 已暂停") : ""),
      ),
    );
    name.onclick = () => modal("edit", task);
    name.disabled = selected;
    row.append(check, name);
    if (!task.done) {
      const play = control(
        selected && t.since ? "pause" : "play",
        selected ? (t.since ? "暂停" : "继续") : "开始 " + task.title,
        "play",
        () => (selected ? $("go").click() : sync("start", { id: task.id })),
      );
      play.disabled = !!t && !selected;
      row.append(play);
    }
    const edit = control("edit", "编辑 " + task.title, "edit", () => modal("edit", task));
    edit.disabled = selected;
    row.append(edit);
    $("tasks").append(row);
  }
  $("carry").hidden = !data.carry;
  $("carry").textContent = "接续昨天未完成的 " + data.carry + " 项任务";
  $("history").hidden = !data.sessions.length;
  $("sessions").replaceChildren();
  for (const r of [...data.sessions].reverse()) entry($("sessions"), r.title, duration(r.seconds));
  if (!dirty) {
    $("note").value = data.note;
    noteDay = data.day;
    $("saved").textContent = data.note ? "已保存" : "";
  }
  $("letters").textContent = $("note").value.length + " / 5000";
  renderStats();
}
function tick() {
  if (!data) return;
  const t = data.timer,
    span = (t || data.tasks.find((x) => !x.done))?.minutes || 25;
  const left = t
    ? Math.max(0, t.left - (t.since ? Math.floor((performance.now() - received) / 1000) : 0))
    : span * 60;
  $("clock").textContent = [Math.floor(left / 60), left % 60]
    .map((x) => String(x).padStart(2, "0"))
    .join(":");
  $("elapsed").style.width = (1 - left / (60 * span)) * 100 + "%";
  if (t && left === 0) sync();
}
function modal(op, task) {
  if (!data) return;
  mode = op;
  editId = task?.id;
  if (op !== "delete") modalRev = { rev: data.rev, day: data.day };
  $("dialogTitle").textContent = {
    add: "添加任务",
    edit: "编辑任务",
    import: "导入学习计划",
    delete: "删除这项任务？",
    finish: "结束本轮专注？",
  }[op];
  $("submit").textContent = {
    add: "添加",
    edit: "保存",
    import: "导入今天",
    delete: "确认删除",
    finish: "结束并记录",
  }[op];
  $("fields").hidden = !["edit", "add"].includes(op);
  $("importer").hidden = op !== "import";
  $("title").value = task?.title || "";
  $("minutes").value = task?.minutes || 25;
  $("file").value = "";
  $("markdown").value = "";
  $("formError").textContent = "";
  $("confirm").textContent =
    op === "delete"
      ? "删除后将保留已记录的专注时长。"
      : op === "finish"
        ? "保留已计时长。任务完成后请手动勾选。"
        : "";
  document.querySelector(".remove")?.remove();
  if (op === "edit") {
    const del = element("button", "danger remove", "删除任务");
    del.type = "button";
    del.onclick = () => modal("delete", task);
    document.querySelector(".end").prepend(del);
  }
  if (!$("modal").open) $("modal").showModal();
  if (!$("fields").hidden) $("title").focus();
}
$("add").onclick = () => modal("add");
$("stop").onclick = () => modal("finish");
$("cancel").onclick = $("close").onclick = () => $("modal").close();
$("carry").onclick = () => sync("carry", {}, "已接续昨天的任务");
$("import").onclick = () => modal("import");
$("file").onchange = async () => {
  const f = $("file").files[0];
  if (!f) return;
  if (f.size > 256000) {
    $("formError").textContent = "文件过大，请选取较小的计划";
    return;
  }
  $("markdown").value = await f.text();
};
$("example").onclick = () =>
  sync(
    "import",
    {
      text: "- [ ] 复查磁瓦缺陷标注（25 分钟）\n- [ ] 对比两组视差图（15 分钟）\n- [ ] 记录实验结果与疑问（10 分钟）",
    },
    "已载入示例任务",
  );
$("presets").onclick = (e) => {
  if (e.target.tagName === "BUTTON") $("minutes").value = e.target.textContent;
};
$("form").onsubmit = (e) => {
  e.preventDefault();
  sync(
    mode,
    {
      ...modalRev,
      id: editId,
      title: $("title").value,
      minutes: Number($("minutes").value),
      text: $("markdown").value,
    },
    "已保存",
  );
};
let originalNote = "";
$("note").oninput = () => {
  if (!dirty) originalNote = data?.note || "";
  dirty = true;
  $("saved").textContent = "未保存";
  $("letters").textContent = $("note").value.length + " / 5000";
};
$("save").onclick = () => {
  if (!data) return;
  if (noteDay !== data.day || (dirty && originalNote !== data.note)) {
    toast("复盘日期或内容已变化，请先复制草稿，刷新后合并");
    return;
  }
  sync("note", { text: $("note").value }, "复盘已保存");
};
function download(name, body, type) {
  const url = URL.createObjectURL(new Blob([body], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}
$("export").onclick = () => {
  if (!data) return;
  const lines = data.tasks.map(
    (t) => "- [" + (t.done ? "x" : " ") + "] " + t.title + "（" + t.minutes + " 分钟）",
  );
  download(
    data.day + "-计划.md",
    "# " + data.day + " 学习计划\n\n## 任务\n" + lines.join("\n") + "\n",
    "text/markdown",
  );
};
$("journal").onclick = () => {
  if (data)
    download(
      data.day + "-七日复盘.txt",
      "\uFEFF" + data.week.map((d) => d.day + "\n" + journal(d)).join("\n\n"),
      "text/plain",
    );
};
$("csv").onclick = () => {
  if (data)
    download(
      data.day + "-周报.csv",
      "\uFEFF日期,完成任务,总任务,专注秒数\r\n" +
        data.week.map((d) => [d.day, d.done, d.total, d.seconds].join(",")).join("\r\n"),
      "text/csv",
    );
};
window.addEventListener("beforeunload", (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = "";
  }
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) sync();
});
setInterval(tick, 250);
setInterval(() => {
  if (!document.hidden && !$("modal").open && !window.getSelection().toString()) sync();
}, 12000);
sync();
