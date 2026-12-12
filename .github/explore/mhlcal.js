const { chromium } = require("playwright");
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  for (const u of ["https://mhl.khl.ru/calendar/1440/00/", "https://mhl.khl.ru/clubs/tolpar/calendar/", "https://mhl.khl.ru/clubs/tolpar/"]) {
    try {
      const r = await p.goto(u, { waitUntil: "domcontentloaded", timeout: 60000 });
      await p.waitForTimeout(4000);
      const t = await p.evaluate(() => document.body.innerText);
      console.log("URL", u, r && r.status(), t.length, (await p.title()).slice(0, 100));
      const L = t.split(/\n+/).map(s => s.trim()).filter(Boolean);
      L.forEach((s, i) => { if (/Толпар/.test(s) && /13|Молот/.test(L.slice(Math.max(0, i - 6), i + 6).join(" "))) console.log("  HIT", L.slice(Math.max(0, i - 6), i + 6).join(" | ").slice(0, 400)); });
      const links = await p.evaluate(() => [...document.querySelectorAll("a")].map(a => a.href).filter(h => /calendar|club|game|match/.test(h)));
      console.log("  LINKS", [...new Set(links)].slice(0, 40).join(" "));
    } catch (e) { console.log("URL", u, "ERR", String(e).slice(0, 200)); }
  }
  await b.close();
})();
