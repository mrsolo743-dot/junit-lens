"""Текстовые форматы отчётов: text, Markdown, аннотации GitHub Actions."""

from __future__ import annotations

import json
from typing import List

from .analyze import VERDICT_LABELS, fmt_time

STATUS_LABELS = {"passed": "прошёл", "failed": "упал", "error": "ошибка", "skipped": "пропущен"}
STATUS_ICONS = {"passed": "✅", "failed": "❌", "error": "💥", "skipped": "⏭️"}


def to_json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def _short(text: str, limit: int = 110) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _md_cell(text: str) -> str:
    return _short(text, 140).replace("|", "\\|").replace("`", "'")


# --------------------------------------------------------------------------
# summary
# --------------------------------------------------------------------------


def summary_text(s: dict, top: int = 10) -> str:
    c = s["counts"]
    bad = c["failed"] + c["error"]
    lines: List[str] = []
    verdict = "ВСЕ ТЕСТЫ ПРОШЛИ" if s["ok"] else f"УПАЛО ТЕСТОВ: {bad}"
    lines.append(f"junit-lens · {s['run']} · {verdict}")
    lines.append("=" * 60)
    lines.append(
        f"Всего: {c['total']}  прошло: {c['passed']}  упало: {c['failed']}  "
        f"ошибок: {c['error']}  пропущено: {c['skipped']}"
    )
    lines.append(f"Доля прошедших: {s['pass_rate'] * 100:.1f}%   Время: {fmt_time(s['time'])}")
    if s["flaky_in_run"]:
        lines.append(f"Прошли только после перезапуска: {len(s['flaky_in_run'])}")
        for tid in s["flaky_in_run"][:top]:
            lines.append(f"  ↻ {tid}")
    if s["clusters"]:
        lines.append("")
        lines.append(f"Причины падений ({len(s['clusters'])}):")
        for i, cl in enumerate(s["clusters"][:top], 1):
            lines.append(f"  {i}. [{cl['count']}×] {cl['type']}: {_short(cl['signature'])}")
            for tid in cl["tests"][:3]:
                lines.append(f"       - {tid}")
            if cl["count"] > 3:
                lines.append(f"       … и ещё {cl['count'] - 3}")
    if s["slowest"]:
        lines.append("")
        lines.append(f"Самые медленные тесты (топ {min(top, len(s['slowest']))}):")
        for item in s["slowest"][:top]:
            lines.append(f"  {fmt_time(item['time']):>10}  {item['id']}")
    suites = [g for g in s["suites"] if g["failed"] + g["error"]]
    if suites:
        lines.append("")
        lines.append("Модули с падениями:" if s.get("group_by") == "classname" else "Сьюты с падениями:")
        for g in suites[:top]:
            lines.append(f"  {g['name']}: {g['failed'] + g['error']} из {g['total']}")
    for w in s["warnings"][:5]:
        lines.append(f"! {w}")
    return "\n".join(lines) + "\n"


def summary_markdown(s: dict, top: int = 10) -> str:
    c = s["counts"]
    bad = c["failed"] + c["error"]
    out: List[str] = []
    head = "✅ Все тесты прошли" if s["ok"] else f"❌ Упало тестов: {bad}"
    out.append(f"### {head}")
    out.append("")
    out.append("| Всего | Прошло | Упало | Ошибки | Пропущено | Доля | Время |")
    out.append("|---:|---:|---:|---:|---:|---:|---:|")
    out.append(
        f"| {c['total']} | {c['passed']} | {c['failed']} | {c['error']} | {c['skipped']} | "
        f"{s['pass_rate'] * 100:.1f}% | {fmt_time(s['time'])} |"
    )
    if s["clusters"]:
        out.append("")
        out.append("#### Причины падений")
        out.append("")
        out.append("| # | Тестов | Тип | Сообщение | Примеры |")
        out.append("|---:|---:|---|---|---|")
        for i, cl in enumerate(s["clusters"][:top], 1):
            ex = "<br>".join(f"`{_md_cell(t)}`" for t in cl["tests"][:3])
            out.append(f"| {i} | {cl['count']} | `{_md_cell(cl['type'])}` | {_md_cell(cl['signature'])} | {ex} |")
    if s["flaky_in_run"]:
        out.append("")
        out.append(f"#### ↻ Прошли после перезапуска ({len(s['flaky_in_run'])})")
        out.append("")
        for tid in s["flaky_in_run"][:top]:
            out.append(f"- `{_md_cell(tid)}`")
    if s["slowest"]:
        out.append("")
        out.append("<details><summary>Самые медленные тесты</summary>")
        out.append("")
        out.append("| Время | Тест |")
        out.append("|---:|---|")
        for item in s["slowest"][:top]:
            out.append(f"| {fmt_time(item['time'])} | `{_md_cell(item['id'])}` |")
        out.append("")
        out.append("</details>")
    return "\n".join(out) + "\n"


def _gh_escape_data(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _gh_escape_prop(text: str) -> str:
    return _gh_escape_data(text).replace(":", "%3A").replace(",", "%2C")


def github_annotations(s: dict, limit: int = 50) -> str:
    """Команды workflow GitHub Actions: ::error для упавших, ::warning для перезапусков."""
    lines: List[str] = []
    for f in s["failures"][:limit]:
        props = []
        if f.get("file"):
            props.append(f"file={_gh_escape_prop(f['file'])}")
            if f.get("line"):
                props.append(f"line={f['line']}")
        props.append(f"title={_gh_escape_prop(f['id'])}")
        msg = f["message"] or f["details"] or STATUS_LABELS[f["status"]]
        lines.append(f"::error {','.join(props)}::{_gh_escape_data(_short(msg, 400))}")
    for tid in s["flaky_in_run"][:limit]:
        lines.append(f"::warning title={_gh_escape_prop(tid)}::{_gh_escape_data('тест прошёл только после перезапуска')}")
    c = s["counts"]
    lines.append(
        f"::notice title=junit-lens::{c['total']} тестов, упало {c['failed'] + c['error']}, "
        f"доля прошедших {s['pass_rate'] * 100:.1f}%"
    )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# flaky
# --------------------------------------------------------------------------


def flaky_text(r: dict, top: int = 20) -> str:
    lines = [f"junit-lens · история {len(r['runs'])} прогонов · тестов: {r['tests']}", "=" * 60]
    v = r["verdicts"]
    lines.append("  ".join(f"{VERDICT_LABELS[k]}: {v.get(k, 0)}" for k in VERDICT_LABELS))
    lines.append("Легенда: P — прошёл, F — упал, R — прошёл после перезапуска, S — пропущен, - — нет в прогоне")
    lines.append("")
    if not r["flaky"]:
        lines.append("Нестабильных тестов не найдено.")
    else:
        lines.append(f"Нестабильные тесты ({len(r['flaky'])}):")
        for h in r["flaky"][:top]:
            lines.append(f"  {h['score']:.2f}  {h['timeline']}  {h['id']}  (падений {h['fails']} из {h['runs']})")
            if h["last_message"]:
                lines.append(f"        ↳ {_short(h['last_message'], 90)}")
    for key, title in (("regressed", "Сломались и не чинятся"), ("broken", "Падают во всех прогонах"),
                       ("recovered", "Починены")):
        if r[key]:
            lines.append("")
            lines.append(f"{title} ({len(r[key])}):")
            for h in r[key][:top]:
                lines.append(f"  {h['timeline']}  {h['id']}")
    return "\n".join(lines) + "\n"


def flaky_markdown(r: dict, top: int = 20) -> str:
    out = [f"### Нестабильные тесты: {len(r['flaky'])} (по {len(r['runs'])} прогонам)", ""]
    if r["flaky"]:
        out.append("| Оценка | История | Тест | Падений | Последняя ошибка |")
        out.append("|---:|---|---|---:|---|")
        for h in r["flaky"][:top]:
            out.append(
                f"| {h['score']:.2f} | `{h['timeline']}` | `{_md_cell(h['id'])}` | "
                f"{h['fails']}/{h['runs']} | {_md_cell(h['last_message'])} |"
            )
    else:
        out.append("Нестабильных тестов не найдено. 🎉")
    if r["regressed"]:
        out.append("")
        out.append(f"#### Сломались ({len(r['regressed'])})")
        for h in r["regressed"][:top]:
            out.append(f"- `{_md_cell(h['id'])}` — `{h['timeline']}`")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# diff
# --------------------------------------------------------------------------

_DIFF_SECTIONS = (
    ("new_failures", "Новые падения", "❌"),
    ("still_failing", "По-прежнему падают", "⚠️"),
    ("fixed", "Починены", "✅"),
    ("added", "Новые тесты", "➕"),
    ("removed", "Удалённые тесты", "➖"),
)


def diff_text(d: dict, top: int = 20) -> str:
    tb, th = d["totals"]["base"], d["totals"]["head"]
    lines = [f"junit-lens diff · {d['base']} → {d['head']}", "=" * 60]
    lines.append(f"Тестов: {tb['total']} → {th['total']}   упало: {tb['bad']} → {th['bad']}   "
                 f"время: {fmt_time(tb['time'])} → {fmt_time(th['time'])}")
    for key, title, _icon in _DIFF_SECTIONS:
        items = d[key]
        if not items:
            continue
        lines.append("")
        lines.append(f"{title} ({len(items)}):")
        for it in items[:top]:
            extra = f" — {_short(it['message'], 80)}" if it["message"] and key in ("new_failures", "still_failing") else ""
            lines.append(f"  {it['id']}{extra}")
        if len(items) > top:
            lines.append(f"  … и ещё {len(items) - top}")
    for key, title in (("slower", "Замедлились"), ("faster", "Ускорились")):
        if d[key]:
            lines.append("")
            lines.append(f"{title} ({len(d[key])}):")
            for it in d[key][:top]:
                lines.append(f"  {fmt_time(it['base']):>9} → {fmt_time(it['head']):<9} {it['id']}")
    changes = ("new_failures", "fixed", "added", "removed", "slower", "faster")
    if not any(d[k] for k in changes):
        lines.append("")
        lines.append("Изменений нет" + (" (упавшие тесты по-прежнему падают)." if d["still_failing"] else "."))
    return "\n".join(lines) + "\n"


def diff_markdown(d: dict, top: int = 20) -> str:
    tb, th = d["totals"]["base"], d["totals"]["head"]
    head = "❌ Есть новые падения" if d["new_failures"] else "✅ Новых падений нет"
    out = [f"### {head}", "", "| | База | Сейчас |", "|---|---:|---:|",
           f"| Тестов | {tb['total']} | {th['total']} |",
           f"| Упало | {tb['bad']} | {th['bad']} |",
           f"| Время | {fmt_time(tb['time'])} | {fmt_time(th['time'])} |"]
    for key, title, icon in _DIFF_SECTIONS:
        items = d[key]
        if not items:
            continue
        out.append("")
        out.append(f"#### {icon} {title} ({len(items)})")
        out.append("")
        for it in items[:top]:
            msg = f" — {_md_cell(it['message'])}" if it["message"] and key in ("new_failures", "still_failing") else ""
            out.append(f"- `{_md_cell(it['id'])}`{msg}")
    if d["slower"]:
        out.append("")
        out.append(f"#### 🐢 Замедлились ({len(d['slower'])})")
        out.append("")
        out.append("| Было | Стало | Тест |")
        out.append("|---:|---:|---|")
        for it in d["slower"][:top]:
            out.append(f"| {fmt_time(it['base'])} | {fmt_time(it['head'])} | `{_md_cell(it['id'])}` |")
    return "\n".join(out) + "\n"
