/* Live bits on stats pages: today's board per airport, and airline planes in the air. */
(() => {
  const LK = window.LK, $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const L = (zh, en) => (document.documentElement.dataset.lang === "en" ? en : zh);
  const twNow = () => new Date(Date.now() + 8 * 3600e3).toISOString();
  const today = twNow().slice(0, 10);
  const bust = "?v=" + Math.floor(Date.now() / 600000);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const mins = (a, b) => (Date.parse(b + ":00Z") - Date.parse(a + ":00Z")) / 60000;
  let fids = null, names = null;
  const getFids = () => fids || (fids = fetch(LK.raw + "/fids/" + today + ".json" + bust).then((r) => r.json()).then((j) => Object.values(j.f)).catch(() => []));
  const getNames = () => names || (names = fetch(LK.base + "/assets/names.json").then((r) => r.json()).catch(() => ({ al: {}, ap: {} })));

  // row: [ap, dir, al, no, other, sched, est, actual, remark, actype, cargo, codeshares, terminal, gate]
  function status(r) {
    const rem = r[8] || "";
    if (/取消|CANCEL/i.test(rem)) return ["bad", L("取消", "Cancelled"), null];
    if (r[7]) {
      const d = mins(r[5], r[7]);
      const verb = r[1] === "D" ? L("已出發", "Departed") : L("已抵達", "Arrived");
      return d > 15 ? ["late", `${verb} +${d}${L(" 分", "m")}`, d] : ["ok", verb, d];
    }
    if (r[6] && mins(r[5], r[6]) > 15) return ["late", L(`延誤，預計 ${r[6].slice(11, 16)}`, `Delayed to ${r[6].slice(11, 16)}`), null];
    return ["", L("表定", "Scheduled"), null];
  }
  function summary(rows) {
    const done = rows.filter((r) => r[7]), cx = rows.filter((r) => /取消|CANCEL/i.test(r[8] || "")).length;
    const ok = done.filter((r) => mins(r[5], r[7]) <= 15).length;
    return { n: rows.length, done: done.length, cx, pct: done.length ? Math.round((100 * ok) / done.length) : null };
  }

  // airports index cards
  const cards = $$("[data-today-ap]");
  if (cards.length) getFids().then((rows) => {
    const draw = () => cards.forEach((el) => {
      const s = summary(rows.filter((r) => r[0] === el.dataset.todayAp));
      if (!s.n) { el.textContent = ""; return; }
      const cls = s.pct == null ? "" : s.pct >= 80 ? "" : s.pct >= 60 ? "late" : "bad";
      el.innerHTML = `<span class="dot ${cls}"></span>` + L(`今天 ${s.done}/${s.n} 班已起降` + (s.pct != null ? `，準點 ${s.pct}%` : "") + (s.cx ? `，取消 ${s.cx}` : ""),
        `Today ${s.done} of ${s.n} done` + (s.pct != null ? `, ${s.pct}% on time` : "") + (s.cx ? `, ${s.cx} cancelled` : ""));
    });
    draw(); document.addEventListener("lk:lang", draw);
  });

  // airport board
  const board = document.querySelector("[data-board-ap]");
  if (board) Promise.all([getFids(), getNames()]).then(([rows, nm]) => {
    const ap = board.dataset.boardAp;
    let dir = "D", showAll = false;
    const tbody = board.querySelector("tbody"), sum = board.querySelector(".board-sum");
    const apName = (c) => { const v = nm.ap[c]; return v ? L(v[0], v[1]) : c; };
    function draw() {
      const list = rows.filter((r) => r[0] === ap && r[1] === dir).sort((a, b) => a[5].localeCompare(b[5]));
      const s = summary(list);
      sum.textContent = list.length ? L(`今天${dir === "D" ? "出發" : "抵達"} ${s.n} 班，已完成 ${s.done} 班` + (s.pct != null ? `，準點率 ${s.pct}%` : "") + (s.cx ? `，取消 ${s.cx} 班` : "") + "。",
        `${s.n} ${dir === "D" ? "departures" : "arrivals"} today, ${s.done} done` + (s.pct != null ? `, ${s.pct}% on time` : "") + (s.cx ? `, ${s.cx} cancelled` : "") + ".") : L("今天的資料還沒進來。", "No data for today yet.");
      const cut = twNow().slice(0, 16);
      const from = new Date(Date.parse(cut + ":00Z") - 2 * 3600e3).toISOString().slice(0, 16);
      const vis = showAll ? list : list.filter((r) => r[5] >= from);
      const hidden = list.length - vis.length;
      tbody.innerHTML = (hidden ? `<tr><td colspan="5"><button type="button" class="live-btn" data-more>${L(`顯示稍早的 ${hidden} 班`, `Show ${hidden} earlier flights`)}</button></td></tr>` : "") +
        vis.map((r) => {
          const [cls, txt] = status(r);
          const cs = r[11] && r[11].length ? `<small class="cs"> ${esc(r[11].slice(0, 2).join(" "))}</small>` : "";
          return `<tr class="${r[7] ? "past" : ""}"><td class="num">${r[5].slice(11, 16)}</td><td><b>${esc(r[2] + r[3])}</b>${cs}</td><td>${esc(apName(r[4]))} <span class="cs">${esc(r[4])}</span></td><td class="num">${r[7] ? r[7].slice(11, 16) : r[6] ? r[6].slice(11, 16) : ""}</td><td><span class="st ${cls}">${esc(txt)}</span></td></tr>`;
        }).join("");
      const more = tbody.querySelector("[data-more]");
      if (more) more.onclick = () => { showAll = true; draw(); };
    }
    $$("[data-dir]", board).forEach((b) => b.addEventListener("click", () => {
      dir = b.dataset.dir; $$("[data-dir]", board).forEach((x) => x.setAttribute("aria-selected", x === b ? "true" : "false")); draw();
    }));
    draw(); document.addEventListener("lk:lang", draw);
  });

  // airline: planes in the air right now
  const inair = document.querySelector("[data-inair]");
  if (inair && inair.dataset.inair) fetch(LK.raw + "/live.json" + bust).then((r) => r.json()).then((j) => {
    const icao = inair.dataset.inair;
    const ps = j.planes.filter((p) => (p[1] || "").startsWith(icao) && /^\D{3}\d/.test(p[1]) && p[4] !== -1);
    if (!ps.length) return;
    inair.querySelector(".chips").innerHTML = ps.slice(0, 40).map((p) => `<li style="padding:0;border:0;background:none"><a href="${LK.base}/?sel=${p[0]}">${esc(p[1])}</a></li>`).join("");
    inair.hidden = false;
  }).catch(() => {});
})();
