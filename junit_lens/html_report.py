"""Автономный HTML-отчёт: один файл без внешних зависимостей."""

from __future__ import annotations

import datetime as _dt
import json
from typing import Optional, Sequence

from .analyze import flaky_report, history, summarize
from .model import Run

_DETAILS_LIMIT = 4000


def build_payload(runs: Sequence[Run], title: Optional[str] = None, top: int = 15) -> dict:
    last = runs[-1]
    summary = summarize(last, top=top)
    timelines = {}
    hist_report = None
    if len(runs) > 1:
        timelines = {h.id: h.timeline for h in history(runs)}
        hist_report = flaky_report(runs)
    tests = []
    for c in last.cases:
        d = c.to_dict()
        d["details"] = d["details"][:_DETAILS_LIMIT]
        d["stdout"] = c.stdout[:_DETAILS_LIMIT]
        d["stderr"] = c.stderr[:_DETAILS_LIMIT]
        d["timeline"] = timelines.get(c.id, "")
        tests.append(d)
    summary.pop("failures", None)  # детали падений уже есть в tests
    return {
        "title": title or f"Отчёт о тестах — {last.name}",
        "generated": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "summary": summary,
        "tests": tests,
        "history": hist_report,
    }


def _safe_json(data: dict) -> str:
    # Экранируем всё, что может закрыть <script> или сломать разбор HTML.
    return (json.dumps(data, ensure_ascii=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def render_html(runs: Sequence[Run], title: Optional[str] = None, top: int = 15) -> str:
    payload = build_payload(runs, title, top)
    page_title = payload["title"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (_TEMPLATE
            .replace("__TITLE__", page_title)
            .replace("__DATA__", _safe_json(payload)))


_TEMPLATE = r"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root {
  --bg: #f6f7f9; --panel: #ffffff; --text: #1d2430; --muted: #5d6878; --line: #e3e7ed;
  --pass: #1f9d55; --fail: #d64545; --error: #b0306f; --skip: #8a94a3; --rerun: #d98b0b;
  --accent: #3b6fd8; --chip: #eef1f5; --code: #f3f5f8;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #12151b; --panel: #1a1f27; --text: #e4e8ee; --muted: #98a2b1; --line: #2a313c;
    --pass: #3cc47a; --fail: #ef6b6b; --error: #e0619f; --skip: #7d8796; --rerun: #f0a93a;
    --accent: #7aa2ff; --chip: #242b35; --code: #151a21;
  }
}
:root[data-theme="dark"] {
  --bg: #12151b; --panel: #1a1f27; --text: #e4e8ee; --muted: #98a2b1; --line: #2a313c;
  --pass: #3cc47a; --fail: #ef6b6b; --error: #e0619f; --skip: #7d8796; --rerun: #f0a93a;
  --accent: #7aa2ff; --chip: #242b35; --code: #151a21;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text);
  font: 14px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
header { padding: 20px 16px 8px; max-width: 1200px; margin: 0 auto; display: flex; gap: 12px;
  align-items: flex-start; justify-content: space-between; flex-wrap: wrap; }
h1 { font-size: 20px; margin: 0; }
.sub { color: var(--muted); font-size: 13px; }
main { max-width: 1200px; margin: 0 auto; padding: 0 16px 40px; }
.badge { display: inline-block; padding: 2px 10px; border-radius: 999px; font-weight: 600; font-size: 13px; color: #fff; }
.badge.ok { background: var(--pass); } .badge.bad { background: var(--fail); }
button { font: inherit; color: inherit; background: var(--panel); border: 1px solid var(--line);
  border-radius: 8px; padding: 6px 12px; cursor: pointer; }
button:hover { border-color: var(--accent); }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin: 12px 0 16px; }
.kpi { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 10px 14px; }
.kpi .v { font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; }
.kpi .l { color: var(--muted); font-size: 12px; }
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 14px; margin-bottom: 16px; }
.panel h2 { font-size: 15px; margin: 0 0 10px; }
.bar { display: flex; height: 10px; border-radius: 5px; overflow: hidden; background: var(--chip); }
.bar span { display: block; height: 100%; }
.tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
.tabs button[aria-selected="true"] { background: var(--accent); border-color: var(--accent); color: #fff; }
.hidden { display: none !important; }
.cluster { border: 1px solid var(--line); border-radius: 8px; margin-bottom: 10px; }
.cluster summary { cursor: pointer; padding: 10px 12px; display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; }
.cluster .count { font-weight: 700; color: var(--fail); min-width: 38px; }
.cluster .type { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px;
  background: var(--chip); padding: 1px 6px; border-radius: 4px; }
.cluster .sig { flex: 1 1 300px; word-break: break-word; }
.cluster ul { margin: 0; padding: 0 12px 10px 30px; }
.cluster li { margin: 4px 0; word-break: break-word; }
pre { background: var(--code); border: 1px solid var(--line); border-radius: 6px; padding: 8px 10px;
  overflow: auto; max-height: 320px; font-size: 12px; white-space: pre-wrap; word-break: break-word; }
.toolbar { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
input[type=search], select { font: inherit; color: inherit; background: var(--bg); border: 1px solid var(--line);
  border-radius: 8px; padding: 6px 10px; }
input[type=search] { flex: 1 1 220px; min-width: 0; }
.tablewrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { color: var(--muted); font-weight: 600; font-size: 12px; cursor: pointer; user-select: none; white-space: nowrap; }
th[data-sort]::after { content: " ↕"; opacity: .4; }
th.asc::after { content: " ↑"; opacity: 1; } th.desc::after { content: " ↓"; opacity: 1; }
td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
td.name { word-break: break-word; }
tr.row { cursor: pointer; }
tr.row:hover td { background: var(--chip); }
.st { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 12px; color: #fff; white-space: nowrap; }
.st.passed { background: var(--pass); } .st.failed { background: var(--fail); }
.st.error { background: var(--error); } .st.skipped { background: var(--skip); }
.tl { display: inline-flex; gap: 2px; vertical-align: middle; }
.tl i { width: 9px; height: 14px; border-radius: 2px; display: inline-block; background: var(--chip); }
.tl i.P { background: var(--pass); } .tl i.F { background: var(--fail); }
.tl i.R { background: var(--rerun); } .tl i.S { background: var(--skip); }
.slow { display: grid; grid-template-columns: 90px 1fr; gap: 6px 10px; align-items: center; }
.slow .t { text-align: right; font-variant-numeric: tabular-nums; color: var(--muted); }
.slow .b { background: var(--chip); border-radius: 4px; position: relative; min-height: 22px; }
.slow .b span { position: absolute; inset: 0 auto 0 0; background: var(--accent); opacity: .25; border-radius: 4px; }
.slow .b em { position: relative; font-style: normal; padding: 2px 6px; display: block; word-break: break-word; }
.chart svg { width: 100%; height: auto; display: block; }
.chart text { fill: var(--muted); font-size: 10px; }
.legend { display: flex; gap: 14px; flex-wrap: wrap; color: var(--muted); font-size: 12px; margin-top: 6px; }
.legend b { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 4px; vertical-align: -1px; }
.empty { color: var(--muted); padding: 10px 0; }
.detail td { background: var(--bg); }
.muted { color: var(--muted); }
.warn { color: var(--rerun); }
@media (max-width: 600px) { .slow { grid-template-columns: 70px 1fr; } th.opt, td.opt { display: none; } }
</style>
</head>
<body>
<header>
  <div>
    <h1 id="title"></h1>
    <div class="sub" id="subtitle"></div>
  </div>
  <div style="display:flex;gap:8px;align-items:center">
    <span id="verdict" class="badge"></span>
    <button id="theme" type="button" title="Переключить тему">◐ Тема</button>
  </div>
</header>
<main>
  <section class="kpis" id="kpis"></section>
  <section class="panel">
    <div class="bar" id="ratio" aria-label="Соотношение статусов"></div>
    <div class="legend">
      <span><b style="background:var(--pass)"></b>прошли</span>
      <span><b style="background:var(--fail)"></b>упали</span>
      <span><b style="background:var(--error)"></b>ошибки</span>
      <span><b style="background:var(--skip)"></b>пропущены</span>
    </div>
  </section>
  <section class="panel chart hidden" id="trendPanel">
    <h2>История прогонов</h2>
    <div id="trend"></div>
    <div class="legend">
      <span><b style="background:var(--pass)"></b>прошли</span>
      <span><b style="background:var(--fail)"></b>упали</span>
      <span><b style="background:var(--skip)"></b>пропущены</span>
      <span><b style="background:var(--accent)"></b>время прогона</span>
    </div>
  </section>
  <nav class="tabs" role="tablist" id="tabs"></nav>
  <section class="panel" data-tab="failures"></section>
  <section class="panel hidden" data-tab="tests">
    <div class="toolbar">
      <input type="search" id="q" placeholder="Поиск по имени, сьюту, сообщению…" aria-label="Поиск">
      <select id="status" aria-label="Статус">
        <option value="">Все статусы</option>
        <option value="bad">Упавшие и ошибки</option>
        <option value="passed">Прошли</option>
        <option value="failed">Упали</option>
        <option value="error">Ошибки</option>
        <option value="skipped">Пропущены</option>
        <option value="rerun">После перезапуска</option>
      </select>
      <select id="suite" aria-label="Группа"><option value="">Все группы</option></select>
    </div>
    <div class="muted" id="count"></div>
    <div class="tablewrap"><table id="testsTable">
      <thead><tr>
        <th data-sort="status">Статус</th>
        <th data-sort="id">Тест</th>
        <th data-sort="suite" class="opt">Сьют</th>
        <th data-sort="time" class="num">Время</th>
        <th class="opt hist-col">История</th>
      </tr></thead>
      <tbody></tbody>
    </table></div>
  </section>
  <section class="panel hidden" data-tab="flaky"></section>
  <section class="panel hidden" data-tab="slow"></section>
  <section class="panel hidden" data-tab="suites"></section>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
(function () {
  "use strict";
  var DATA = JSON.parse(document.getElementById("data").textContent);
  var S = DATA.summary, H = DATA.history;
  var STATUS = { passed: "прошёл", failed: "упал", error: "ошибка", skipped: "пропущен" };
  var VERDICT = { stable: "стабилен", flaky: "нестабилен", broken: "сломан", regressed: "сломался", recovered: "починен" };

  function el(tag, attrs) {
    var node = document.createElement(tag);
    if (attrs) for (var k in attrs) {
      if (k === "text") node.textContent = attrs[k];
      else if (k === "cls") node.className = attrs[k];
      else node.setAttribute(k, attrs[k]);
    }
    for (var i = 2; i < arguments.length; i++) {
      var ch = arguments[i];
      if (ch == null) continue;
      node.appendChild(typeof ch === "string" ? document.createTextNode(ch) : ch);
    }
    return node;
  }
  function fmtTime(s) {
    if (s < 1) return Math.round(s * 1000) + " мс";
    if (s < 60) return s.toFixed(2) + " с";
    var m = Math.floor(Math.round(s) / 60), sec = Math.round(s) % 60;
    if (m < 60) return m + " мин " + sec + " с";
    return Math.floor(m / 60) + " ч " + (m % 60) + " мин";
  }
  function timeline(str) {
    var box = el("span", { cls: "tl", title: str });
    for (var i = 0; i < str.length; i++) {
      var c = str[i];
      var label = { P: "прошёл", F: "упал", R: "прошёл после перезапуска", S: "пропущен", "-": "нет в прогоне" }[c];
      box.appendChild(el("i", { cls: c === "-" ? "" : c, title: "прогон " + (i + 1) + ": " + label }));
    }
    return box;
  }

  // ---------- шапка, KPI ----------
  var c = S.counts, bad = c.failed + c.error;
  document.getElementById("title").textContent = DATA.title;
  document.getElementById("subtitle").textContent =
    "Прогон: " + S.run + (S.timestamp ? " · " + S.timestamp : "") + " · отчёт создан " + DATA.generated +
    (H ? " · прогонов в истории: " + H.runs.length : "");
  var v = document.getElementById("verdict");
  v.textContent = S.ok ? "Все тесты прошли" : "Упало: " + bad;
  v.className = "badge " + (S.ok ? "ok" : "bad");
  var kpis = [
    ["Всего тестов", c.total], ["Прошли", c.passed], ["Упали", c.failed], ["Ошибки", c.error],
    ["Пропущены", c.skipped], ["Доля прошедших", (S.pass_rate * 100).toFixed(1) + "%"], ["Время", fmtTime(S.time)]
  ];
  if (S.flaky_in_run.length) kpis.push(["После перезапуска", S.flaky_in_run.length]);
  var kbox = document.getElementById("kpis");
  kpis.forEach(function (k) { kbox.appendChild(el("div", { cls: "kpi" }, el("div", { cls: "v", text: String(k[1]) }), el("div", { cls: "l", text: k[0] }))); });
  var ratio = document.getElementById("ratio");
  [["passed", "--pass"], ["failed", "--fail"], ["error", "--error"], ["skipped", "--skip"]].forEach(function (p) {
    if (!c.total || !c[p[0]]) return;
    ratio.appendChild(el("span", { style: "width:" + (c[p[0]] / c.total * 100) + "%;background:var(" + p[1] + ")", title: STATUS[p[0]] + ": " + c[p[0]] }));
  });

  // ---------- тренд ----------
  if (H && H.trend.length > 1) {
    document.getElementById("trendPanel").classList.remove("hidden");
    var T = H.trend, W = 760, HH = 200, pad = 28, n = T.length;
    var maxTotal = Math.max.apply(null, T.map(function (t) { return t.total; })) || 1;
    var maxTime = Math.max.apply(null, T.map(function (t) { return t.time; })) || 1;
    var bw = (W - pad * 2) / n;
    var NS = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 " + W + " " + HH);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Результаты по прогонам");
    function s(tag, attrs, text) {
      var node = document.createElementNS(NS, tag);
      for (var k in attrs) node.setAttribute(k, attrs[k]);
      if (text != null) node.textContent = text;
      return node;
    }
    var pts = [];
    T.forEach(function (t, i) {
      var x = pad + i * bw + bw * 0.15, w = bw * 0.7, y = HH - pad, scale = (HH - pad * 2) / maxTotal;
      var g = s("g", {});
      g.appendChild(s("title", {}, t.run + ": прошло " + t.passed + ", упало " + t.failed + ", пропущено " + t.skipped + ", " + fmtTime(t.time)));
      [["passed", "var(--pass)"], ["failed", "var(--fail)"], ["skipped", "var(--skip)"]].forEach(function (p) {
        var h = t[p[0]] * scale;
        if (h <= 0) return;
        y -= h;
        g.appendChild(s("rect", { x: x, y: y, width: w, height: h, fill: p[1], rx: 1.5 }));
      });
      if (n <= 20 || i % Math.ceil(n / 20) === 0) g.appendChild(s("text", { x: x + w / 2, y: HH - pad + 14, "text-anchor": "middle" }, t.run.length > 10 ? t.run.slice(0, 9) + "…" : t.run));
      svg.appendChild(g);
      pts.push((x + w / 2) + "," + (pad + (1 - t.time / maxTime) * (HH - pad * 2)));
    });
    svg.appendChild(s("polyline", { points: pts.join(" "), fill: "none", stroke: "var(--accent)", "stroke-width": 2 }));
    svg.appendChild(s("text", { x: 2, y: pad - 6 }, "тестов: " + maxTotal + " · макс. время " + fmtTime(maxTime)));
    document.getElementById("trend").appendChild(svg);
  }

  // ---------- вкладки ----------
  var tabs = [["failures", "Падения (" + bad + ")"], ["tests", "Все тесты (" + c.total + ")"]];
  if (H) tabs.push(["flaky", "Нестабильные (" + H.flaky.length + ")"]);
  var GROUP = S.group_by === "classname" ? "Модули" : "Сьюты";
  tabs.push(["slow", "Медленные"], ["suites", GROUP + " (" + S.suites.length + ")"]);
  var nav = document.getElementById("tabs");
  function show(name) {
    nav.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-selected", b.dataset.name === name ? "true" : "false"); });
    document.querySelectorAll("section[data-tab]").forEach(function (sec) { sec.classList.toggle("hidden", sec.dataset.tab !== name); });
    try { history.replaceState(null, "", "#" + name); } catch (e) {}
  }
  tabs.forEach(function (t) {
    var b = el("button", { type: "button", role: "tab", text: t[1] });
    b.dataset.name = t[0];
    b.addEventListener("click", function () { show(t[0]); });
    nav.appendChild(b);
  });

  var byId = {};
  DATA.tests.forEach(function (t) { byId[t.id] = t; });

  // ---------- падения ----------
  var fsec = document.querySelector('[data-tab="failures"]');
  fsec.appendChild(el("h2", { text: "Причины падений" }));
  if (!S.clusters.length) fsec.appendChild(el("div", { cls: "empty", text: "Падений нет 🎉" }));
  S.clusters.forEach(function (cl, idx) {
    var d = el("details", { cls: "cluster" });
    if (idx < 3) d.open = true;
    d.appendChild(el("summary", null, el("span", { cls: "count", text: cl.count + "×" }), el("span", { cls: "type", text: cl.type }), el("span", { cls: "sig", text: cl.signature })));
    var ul = el("ul");
    cl.tests.forEach(function (id) {
      var t = byId[id] || {};
      var li = el("li", null, el("b", { text: id }), t.file ? el("span", { cls: "muted", text: "  " + t.file + (t.line ? ":" + t.line : "") }) : null);
      if (t.details || t.message) li.appendChild(el("pre", { text: t.details || t.message }));
      ul.appendChild(li);
    });
    d.appendChild(ul);
    fsec.appendChild(d);
  });

  // ---------- все тесты ----------
  var suiteSel = document.getElementById("suite");
  S.suites.map(function (g) { return g.name; }).sort().forEach(function (n) { suiteSel.appendChild(el("option", { value: n, text: n })); });
  if (!H) document.querySelectorAll(".hist-col").forEach(function (n) { n.classList.add("hidden"); });
  var sortKey = "status", sortDir = 1, ORDER = { error: 0, failed: 1, passed: 3, skipped: 4 };
  var tbody = document.querySelector("#testsTable tbody");
  var LIMIT = 500;
  function renderTests() {
    var q = document.getElementById("q").value.trim().toLowerCase();
    var st = document.getElementById("status").value, su = suiteSel.value;
    var rows = DATA.tests.filter(function (t) {
      if (st === "bad" && t.status !== "failed" && t.status !== "error") return false;
      if (st === "rerun" && !(t.reruns > 0 && t.status === "passed")) return false;
      if (st && st !== "bad" && st !== "rerun" && t.status !== st) return false;
      if (su && (S.group_by === "classname" ? t.classname : t.suite) !== su) return false;
      if (q && (t.id + " " + t.suite + " " + t.message + " " + t.file).toLowerCase().indexOf(q) < 0) return false;
      return true;
    });
    rows.sort(function (a, b) {
      var x, y;
      if (sortKey === "time") { x = a.time; y = b.time; }
      else if (sortKey === "status") { x = ORDER[a.status] - (a.reruns && a.status === "passed" ? 1 : 0); y = ORDER[b.status] - (b.reruns && b.status === "passed" ? 1 : 0); }
      else { x = String(a[sortKey]).toLowerCase(); y = String(b[sortKey]).toLowerCase(); }
      if (x < y) return -sortDir; if (x > y) return sortDir;
      return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
    });
    tbody.textContent = "";
    rows.slice(0, LIMIT).forEach(function (t) {
      var badge = el("span", { cls: "st " + t.status, text: STATUS[t.status] });
      var nameCell = el("td", { cls: "name" }, t.name);
      if (t.classname) nameCell.appendChild(el("div", { cls: "muted", text: t.classname }));
      if (t.reruns && t.status === "passed") nameCell.appendChild(el("div", { cls: "warn", text: "↻ прошёл после перезапуска (" + t.reruns + ")" }));
      var tr = el("tr", { cls: "row" }, el("td", null, badge), nameCell, el("td", { cls: "opt", text: t.suite }),
        el("td", { cls: "num", text: fmtTime(t.time) }), el("td", { cls: "opt" + (H ? "" : " hidden") }, t.timeline ? timeline(t.timeline) : null));
      tr.addEventListener("click", function () {
        var next = tr.nextSibling;
        if (next && next.classList && next.classList.contains("detail")) { next.remove(); return; }
        var body = el("td", { colspan: "5" });
        body.appendChild(el("div", { cls: "muted", text: (t.file ? t.file + (t.line ? ":" + t.line : "") + " · " : "") + "id: " + t.id }));
        if (t.message) body.appendChild(el("div", { text: (t.type ? t.type + ": " : "") + t.message }));
        if (t.details) body.appendChild(el("pre", { text: t.details }));
        if (t.stdout) body.appendChild(el("div", null, el("b", { text: "stdout" }), el("pre", { text: t.stdout })));
        if (t.stderr) body.appendChild(el("div", null, el("b", { text: "stderr" }), el("pre", { text: t.stderr })));
        if (!t.message && !t.details && !t.stdout && !t.stderr) body.appendChild(el("div", { cls: "muted", text: "Подробностей нет." }));
        tr.parentNode.insertBefore(el("tr", { cls: "detail" }, body), tr.nextSibling);
      });
      tbody.appendChild(tr);
    });
    document.getElementById("count").textContent = "Показано " + Math.min(rows.length, LIMIT) + " из " + rows.length +
      (rows.length > LIMIT ? " (уточните фильтр)" : "");
  }
  document.querySelectorAll("#testsTable th[data-sort]").forEach(function (th) {
    th.addEventListener("click", function () {
      var k = th.dataset.sort;
      if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = k === "time" ? -1 : 1; }
      document.querySelectorAll("#testsTable th").forEach(function (h) { h.classList.remove("asc", "desc"); });
      th.classList.add(sortDir > 0 ? "asc" : "desc");
      renderTests();
    });
  });
  ["q", "status"].forEach(function (id) { document.getElementById(id).addEventListener("input", renderTests); });
  suiteSel.addEventListener("input", renderTests);
  renderTests();

  // ---------- нестабильные ----------
  if (H) {
    var fl = document.querySelector('[data-tab="flaky"]');
    fl.appendChild(el("h2", { text: "Нестабильные тесты по " + H.runs.length + " прогонам" }));
    fl.appendChild(el("div", { cls: "muted", text: Object.keys(VERDICT).map(function (k) { return VERDICT[k] + ": " + (H.verdicts[k] || 0); }).join(" · ") }));
    function histTable(list, title, withScore) {
      fl.appendChild(el("h2", { text: title + " (" + list.length + ")", style: "margin-top:14px" }));
      if (!list.length) { fl.appendChild(el("div", { cls: "empty", text: "Нет." })); return; }
      var tb = el("tbody");
      list.forEach(function (h) {
        tb.appendChild(el("tr", null,
          withScore ? el("td", { cls: "num", text: h.score.toFixed(2) }) : null,
          el("td", null, timeline(h.timeline)),
          el("td", { cls: "name" }, h.id, h.last_message ? el("div", { cls: "muted", text: h.last_message }) : null),
          el("td", { cls: "num", text: h.fails + "/" + h.runs })));
      });
      fl.appendChild(el("div", { cls: "tablewrap" }, el("table", null, el("thead", null, el("tr", null,
        withScore ? el("th", { text: "Оценка" }) : null, el("th", { text: "История" }), el("th", { text: "Тест" }), el("th", { text: "Падений" }))), tb)));
    }
    histTable(H.flaky, "Нестабильные", true);
    histTable(H.regressed, "Сломались", false);
    histTable(H.broken, "Падают всегда", false);
    histTable(H.recovered, "Починены", false);
  }

  // ---------- медленные ----------
  var sl = document.querySelector('[data-tab="slow"]');
  sl.appendChild(el("h2", { text: "Самые медленные тесты" }));
  var maxT = S.slowest.length ? S.slowest[0].time || 1 : 1;
  var grid = el("div", { cls: "slow" });
  S.slowest.forEach(function (it) {
    grid.appendChild(el("div", { cls: "t", text: fmtTime(it.time) }));
    grid.appendChild(el("div", { cls: "b" }, el("span", { style: "width:" + Math.max(1, it.time / maxT * 100) + "%" }), el("em", { text: it.id })));
  });
  sl.appendChild(S.slowest.length ? grid : el("div", { cls: "empty", text: "Нет данных." }));

  // ---------- сьюты ----------
  var su = document.querySelector('[data-tab="suites"]');
  su.appendChild(el("h2", { text: GROUP }));
  var stb = el("tbody");
  S.suites.forEach(function (g) {
    var b = g.failed + g.error;
    stb.appendChild(el("tr", null, el("td", { cls: "name", text: g.name }), el("td", { cls: "num", text: String(g.total) }),
      el("td", { cls: "num", text: String(b), style: b ? "color:var(--fail);font-weight:600" : "" }),
      el("td", { cls: "num", text: String(g.skipped) }), el("td", { cls: "num", text: fmtTime(g.time) })));
  });
  su.appendChild(el("div", { cls: "tablewrap" }, el("table", null, el("thead", null, el("tr", null,
    el("th", { text: S.group_by === "classname" ? "Модуль" : "Сьют" }), el("th", { text: "Тестов" }), el("th", { text: "Упало" }), el("th", { text: "Пропущено" }), el("th", { text: "Время" }))), stb)));

  // ---------- тема ----------
  var root = document.documentElement;
  try { var saved = localStorage.getItem("junit-lens-theme"); if (saved) root.dataset.theme = saved; } catch (e) {}
  document.getElementById("theme").addEventListener("click", function () {
    var dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("junit-lens-theme", root.dataset.theme); } catch (e) {}
  });

  var start = (location.hash || "").slice(1);
  show(tabs.some(function (t) { return t[0] === start; }) ? start : (bad ? "failures" : (H && H.flaky.length ? "flaky" : "tests")));
})();
</script>
</body>
</html>
"""
