const { chromium } = require("playwright");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const fs = require("node:fs"),
  path = require("node:path"),
  os = require("node:os");
const assert = require("node:assert/strict");
(async () => {
  const workspace = fs.mkdtempSync(path.join(os.tmpdir(), "studio-e2e-"));
  const child = spawn(
    process.env.PYTHON || "python",
    ["-X", "utf8", "studio.py", "--no-browser", "--workspace", workspace],
    { cwd: path.join(__dirname, ".."), stdio: ["ignore", "pipe", "inherit"] },
  );
  let b;
  try {
    const url = await new Promise((resolve, reject) => {
      const deadline = setTimeout(() => reject(new Error("Studio did not start")), 10000);
      deadline.unref();
      child.on("error", reject);
      child.once("exit", () => reject(new Error("Studio exited")));
      let out = "";
      child.stdout.on("data", (buf) => {
        out += buf.toString();
        const m = out.match(/http:\/\/127\.0\.0\.1:\d+\s/);
        if (m) {
          clearTimeout(deadline);
          resolve(m[0].trim());
        }
      });
    });
    b = await chromium.launch({
      channel: process.env.BROWSER_CHANNEL || undefined,
      headless: true,
    });
    const p = await b.newPage({ viewport: { width: 1380, height: 1050 } });
    p.setDefaultTimeout(6000);
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    const click = (s) => p.locator(s).first().click(),
      fill = (s, v) => p.locator(s).fill(v),
      see = (s) => p.locator(s).first().waitFor({ state: "visible" });
    await p.goto(url);
    await see("#example");
    await click("#example");
    await see(".task");
    await click("#add");
    await fill("#title", "复盘小目标漏检原因");
    await fill("#minutes", "35");
    await click("#submit");
    await see(".task:nth-child(4)");
    await click(".tick");
    await see(".tick.done");
    await click("#go");
    await p.waitForFunction(() => document.querySelector("#clock").textContent.startsWith("14:"));
    await p.reload();
    await see("#stop");
    await click("#go");
    await p.waitForFunction(() => document.querySelector("#phase").textContent === "已暂停");
    await click("#go");
    await p.waitForFunction(() => document.querySelector("#phase").textContent === "专注进行中");
    await click("#stop");
    await click("#submit");
    await see("#history");
    await fill("#note", "已核对 11 个漏检样本，明天比较两种报警规则。");
    await click("#save");
    await p.waitForFunction(() => document.querySelector("#saved").textContent === "已保存");
    await p.reload();
    await see(".task");
    assert((await p.inputValue("#note")).includes("11"));
    await click(".edit");
    await fill("#title", "核对磁瓦图像与标注");
    await click("#submit");
    await see("text=核对磁瓦图像与标注");
    await click('a[href="#review"]');
    await see("#bigchart");
    const download = p.waitForEvent("download");
    await click("#csv");
    assert((await download).suggestedFilename().endsWith(".csv"));
    await click("summary");
    assert((await p.locator(".journal").first().textContent()).includes("11"));
    const file = p.waitForEvent("download");
    await click("#journal");
    assert(fs.readFileSync(await (await file).path(), "utf8").includes("两种报警规则"));
    await click('nav a[href="#today"]');
    await click("#import");
    await fill("#markdown", "- [ ] 实验核对（10 分钟）");
    await click("#submit");
    await see(".task:nth-child(5)");
    await click(".task:nth-child(5) .edit");
    await click(".remove");
    await click("#submit");
    await p.locator(".task:nth-child(5)").waitFor({ state: "detached" });
    await p.setViewportSize({ width: 390, height: 830 });
    assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), 390);

    assert.deepEqual(errors, []);
    console.log("Passed Studio browser flows");
  } finally {
    if (child.pid && child.exitCode === null && child.signalCode === null) {
      const closed = once(child, "close");
      child.kill();
      await closed;
    }
    if (b) await b.close();
    fs.rmSync(workspace, { recursive: true, force: true });
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
