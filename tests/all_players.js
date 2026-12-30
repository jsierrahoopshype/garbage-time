// All Players on phones: one list, 50 at a time; search, letters and sorting over all of it.
// Run: node tests/all_players.js   (needs playwright; NODE_PATH may point to it)
const http = require("http"), fs = require("fs"), path = require("path");
const { chromium } = require("playwright");
const ROOT = path.join(__dirname, "..");
let bad = 0;
const ok = (name, good, extra) => { if (!good) bad++; console.log((good ? "PASS " : "FAIL ") + name + (good ? "" : "  " + JSON.stringify(extra))); };
(async () => {
  const srv = http.createServer((q, s) => {
    const f = path.join(ROOT, q.url.split("?")[0]);
    fs.readFile(f, (e, d) => { s.writeHead(e ? 404 : 200, { "content-type": f.endsWith(".css") ? "text/css" : f.endsWith(".js") ? "text/javascript" : "text/html" }); s.end(d); });
  }).listen(0);
  const U = "http://localhost:" + srv.address().port + "/p/index.html";
  const b = await chromium.launch();
  const open = async (w) => {
    const p = await (await b.newContext({ viewport: { width: w, height: 844 } })).newPage();
    p.errs = []; p.on("pageerror", (e) => p.errs.push(e.message));
    await p.route("**/*", (r) => (r.request().url().startsWith("http://localhost") ? r.continue() : r.abort()));
    await p.goto(U); return p;
  };
  const st = (p) => p.evaluate(() => {
    const all = [...document.querySelectorAll("table.lb tbody tr")], v = all.filter((r) => r.offsetHeight), m = document.querySelector(".ap-more");
    return { all: all.length, seen: v.length, first: v[0] && v[0].querySelector("a").textContent, gp: v.slice(0, 3).map((r) => +r.cells[1].textContent), more: m && m.offsetHeight ? m.textContent : "",
      screens: document.documentElement.scrollHeight / 844, y: Math.round(scrollY), wide: document.documentElement.scrollWidth > innerWidth, tall: v.length ? Math.max(...v.map((r) => r.offsetHeight)) : 0 };
  });
  const n = (fs.readFileSync(path.join(ROOT, "p/index.html"), "utf8").match(/<tr><td class="left">/g) || []).length, N = n.toLocaleString("en-US");
  for (const w of [360, 390]) {
    const p = await open(w); let s = await st(p);
    ok(w + ": 50 of " + N + " first, all in the page, 12 screens or less", s.all === n && s.seen === 50 && s.more === "Show 50 more of " + N && s.screens <= 12 && !s.wide && s.tall <= 66, s);
    if (w === 390) {
      await p.click(".ap-more"); s = await st(p); ok("a tap adds 50", s.seen === 100, s);
      await p.fill(".ap-tools input", "wembanyama"); s = await st(p); ok("the search finds a player past the first 50", s.seen === 1 && /Wembanyama/.test(s.first) && !s.more, s);
      await p.fill(".ap-tools input", "zzzz"); s = await st(p); ok("no match says so", s.seen === 0 && await p.isVisible(".ap-none"), s);
      await p.fill(".ap-tools input", ""); await p.selectOption(".ap-tools select", "Z"); s = await st(p); ok("a letter shows only that letter", s.seen > 5 && s.seen < 50 && s.first[0] === "Z", s);
      await p.selectOption(".ap-tools select", ""); await p.click("table.lb thead th:nth-child(2)"); s = await st(p);
      const top = await p.evaluate(() => Math.max(...[...document.querySelectorAll("table.lb tbody tr")].map((r) => +r.cells[1].textContent)));
      ok("a header sorts all the players, not one letter", s.gp[0] === top && s.gp[0] >= s.gp[1] && s.seen === 50, s);
      await p.click(".ap-more"); await p.evaluate(() => scrollTo(0, 4000)); const a = await st(p);
      await p.goto(U.replace("index", "aaron-gordon")); await p.goBack(); await p.waitForTimeout(400); s = await st(p);
      ok("Back: same order, as many players, same place", s.seen === 100 && s.first === a.first && Math.abs(s.y - 4000) < 3, [a, s]);
      await p.setViewportSize({ width: 1000, height: 844 }); await p.waitForTimeout(100); s = await st(p);
      ok("a wider window gets its letters back", s.seen === n && await p.locator(".dir-letter:visible").count() > 20 && s.first[0] === "A", s);
    }
    ok(w + ": no errors", !p.errs.length, p.errs);
  }
  const d = await open(1280), s = await st(d); ok("desktop: every player under his letter, no tools", s.all === n && s.seen === n && !(await d.locator(".ap-tools").count()), s);
  await b.close(); srv.close(); console.log(bad ? bad + " FAILED" : "all passed"); process.exit(bad ? 1 : 0);
})();
