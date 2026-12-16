"""Анализ: сводка, кластеры падений, медленные тесты, история и flaky, diff."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .model import PASSED, SKIPPED, Run, TestCase

# --------------------------------------------------------------------------
# Нормализация сообщений об ошибках
# --------------------------------------------------------------------------

_NORMALIZERS = [
    (re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"), "<uuid>"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?"), "<ts>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "<ip>"),
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<hex>"),
    (re.compile(r"\b[0-9a-f]{12,40}\b"), "<hash>"),
    (re.compile(r"(?:[A-Za-z]:)?(?:[\\/][\w.\-]+){2,}"), "<path>"),
    (re.compile(r"(?<![A-Za-z_<])\d+(?:\.\d+)?"), "<n>"),
    (re.compile(r"\s+"), " "),
]


def first_line(case: TestCase) -> str:
    text = case.message or case.details
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def normalize_message(text: str, limit: int = 200) -> str:
    """Убирает из сообщения изменчивые части, чтобы похожие падения склеились.

    >>> normalize_message("timeout after 3000ms at 0x7ffe12")
    'timeout after <n>ms at <hex>'
    """
    out = text.strip()
    for rx, repl in _NORMALIZERS:
        out = rx.sub(repl, out)
    out = out.strip()
    return out[:limit] + ("…" if len(out) > limit else "")


@dataclass
class Cluster:
    key: str
    type: str
    signature: str
    example: str
    tests: List[TestCase] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "type": self.type,
            "signature": self.signature,
            "example": self.example,
            "count": len(self.tests),
            "tests": [t.id for t in self.tests],
        }


def cluster_failures(cases: Sequence[TestCase]) -> List[Cluster]:
    """Группирует упавшие тесты по (тип ошибки, нормализованное сообщение)."""
    clusters: Dict[str, Cluster] = {}
    for c in cases:
        if not c.is_bad:
            continue
        msg = first_line(c)
        sig = normalize_message(msg) or "(без сообщения)"
        etype = c.type or c.status
        key = f"{etype}|{sig}"
        if key not in clusters:
            clusters[key] = Cluster(key=key, type=etype, signature=sig, example=msg)
        clusters[key].tests.append(c)
    return sorted(clusters.values(), key=lambda cl: (-len(cl.tests), cl.signature))


# --------------------------------------------------------------------------
# Сводка одного прогона
# --------------------------------------------------------------------------


def slowest(cases: Sequence[TestCase], top: int = 10) -> List[TestCase]:
    return sorted(cases, key=lambda c: (-c.time, c.id))[:top]


def group_stats(cases: Sequence[TestCase], key: str = "suite") -> List[dict]:
    """Статистика по сьютам / файлам / классам."""
    groups: Dict[str, dict] = {}
    for c in cases:
        k = getattr(c, key) or "(нет)"
        g = groups.setdefault(k, {"name": k, "total": 0, "passed": 0, "failed": 0,
                                  "error": 0, "skipped": 0, "time": 0.0})
        g["total"] += 1
        g[c.status] += 1
        g["time"] += c.time
    for g in groups.values():
        g["time"] = round(g["time"], 6)
    return sorted(groups.values(), key=lambda g: (-(g["failed"] + g["error"]), -g["time"], g["name"]))


def group_key(cases: Sequence[TestCase]) -> str:
    """По чему группировать: по сьютам, а если сьют один (как у pytest) — по классам/модулям."""
    suites = {c.suite for c in cases}
    classes = {c.classname for c in cases if c.classname}
    return "classname" if len(suites) <= 1 and len(classes) > 1 else "suite"


def summarize(run: Run, top: int = 10) -> dict:
    counts = run.counts()
    gkey = group_key(run.cases)
    return {
        "run": run.name,
        "sources": run.sources,
        "timestamp": run.timestamp,
        "counts": counts,
        "pass_rate": round(run.pass_rate, 6),
        "time": round(run.total_time, 6),
        "tests_time": round(sum(c.time for c in run.cases), 6),
        "ok": run.ok,
        "flaky_in_run": [c.id for c in run.cases if c.flaky_in_run],
        "clusters": [cl.to_dict() for cl in cluster_failures(run.cases)],
        "failures": [c.to_dict() for c in run.cases if c.is_bad],
        "slowest": [{"id": c.id, "time": round(c.time, 6), "status": c.status} for c in slowest(run.cases, top)],
        "group_by": gkey,
        "suites": group_stats(run.cases, gkey),
        "warnings": run.warnings,
    }


# --------------------------------------------------------------------------
# Пороги для CI
# --------------------------------------------------------------------------


@dataclass
class Gate:
    fail_on: str = "failures"  # failures | errors | none
    min_pass_rate: Optional[float] = None  # 0..100
    max_test_time: Optional[float] = None  # секунды на один тест
    max_total_time: Optional[float] = None  # секунды на весь прогон
    allow_flaky: bool = True


def check_gate(run: Run, gate: Gate) -> List[str]:
    """Возвращает список нарушений (пустой — всё хорошо)."""
    problems: List[str] = []
    counts = run.counts()
    if gate.fail_on == "failures" and (counts["failed"] + counts["error"]):
        problems.append(f"упало тестов: {counts['failed'] + counts['error']}")
    elif gate.fail_on == "errors" and counts["error"]:
        problems.append(f"тестов с ошибкой (error): {counts['error']}")
    if gate.min_pass_rate is not None and run.pass_rate * 100 + 1e-9 < gate.min_pass_rate:
        problems.append(f"доля прошедших {run.pass_rate * 100:.1f}% < {gate.min_pass_rate:g}%")
    if gate.max_test_time is not None:
        slow = [c for c in run.cases if c.time > gate.max_test_time]
        if slow:
            names = ", ".join(c.id for c in slowest(slow, 3))
            problems.append(f"тестов дольше {gate.max_test_time:g} с: {len(slow)} ({names})")
    if gate.max_total_time is not None and run.total_time > gate.max_total_time:
        problems.append(f"прогон длился {run.total_time:.1f} с > {gate.max_total_time:g} с")
    if not gate.allow_flaky:
        flaky = [c.id for c in run.cases if c.flaky_in_run]
        if flaky:
            problems.append(f"тесты прошли только после перезапуска: {len(flaky)}")
    return problems


# --------------------------------------------------------------------------
# История прогонов и нестабильные тесты
# --------------------------------------------------------------------------

STABLE = "stable"
FLAKY = "flaky"
BROKEN = "broken"
REGRESSED = "regressed"
RECOVERED = "recovered"

VERDICT_LABELS = {
    STABLE: "стабилен",
    FLAKY: "нестабилен",
    BROKEN: "сломан",
    REGRESSED: "сломался",
    RECOVERED: "починен",
}


@dataclass
class TestHistory:
    id: str
    # По одному символу на прогон: P — прошёл, F — упал, S — пропущен, R — прошёл после
    # перезапуска, '-' — теста в прогоне нет.
    timeline: str
    runs: int
    passes: int
    fails: int
    reruns: int
    flips: int
    verdict: str
    score: float
    last_message: str = ""
    avg_time: float = 0.0

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "timeline": self.timeline,
            "runs": self.runs,
            "passes": self.passes,
            "fails": self.fails,
            "reruns": self.reruns,
            "flips": self.flips,
            "verdict": self.verdict,
            "score": round(self.score, 4),
            "fail_rate": round(self.fails / self.runs, 4) if self.runs else 0.0,
            "last_message": self.last_message,
            "avg_time": round(self.avg_time, 6),
        }


def _symbol(case: Optional[TestCase]) -> str:
    if case is None:
        return "-"
    if case.status == SKIPPED:
        return "S"
    if case.is_bad:
        return "F"
    return "R" if case.flaky_in_run else "P"


def classify(outcomes: str) -> str:
    """Классифицирует последовательность исходов (только P/F/R).

    P…P / R → stable/flaky; F…F → broken; P…PF…F → regressed; F…FP…P → recovered;
    всё, где статус переключался больше одного раза или были перезапуски, → flaky.
    """
    if not outcomes:
        return STABLE
    if "R" in outcomes:
        return FLAKY
    flips = sum(1 for a, b in zip(outcomes, outcomes[1:]) if a != b)
    if flips == 0:
        return BROKEN if outcomes[0] == "F" else STABLE
    if flips == 1:
        return REGRESSED if outcomes[-1] == "F" else RECOVERED
    return FLAKY


def history(runs: Sequence[Run]) -> List[TestHistory]:
    """Строит историю каждого теста по прогонам (в порядке передачи)."""
    maps = [r.by_id() for r in runs]
    ids: List[str] = []
    seen = set()
    for r in runs:
        for c in r.cases:
            if c.id not in seen:
                seen.add(c.id)
                ids.append(c.id)
    result: List[TestHistory] = []
    for tid in ids:
        cases = [m.get(tid) for m in maps]
        timeline = "".join(_symbol(c) for c in cases)
        outcomes = timeline.replace("-", "").replace("S", "")
        flips = sum(1 for a, b in zip(outcomes, outcomes[1:]) if (a == "F") != (b == "F"))
        fails = outcomes.count("F")
        passes = len(outcomes) - fails
        reruns = sum(c.reruns for c in cases if c is not None)
        verdict = classify(outcomes)
        n = len(outcomes)
        # Оценка нестабильности 0..1: частота переключений + вклад перезапусков,
        # с поправкой на малое число прогонов.
        flip_rate = flips / (n - 1) if n > 1 else 0.0
        rerun_rate = outcomes.count("R") / n if n else 0.0
        confidence = min(1.0, n / 5)
        score = min(1.0, (flip_rate + rerun_rate) * confidence) if verdict == FLAKY else 0.0
        bad = [c for c in cases if c is not None and c.is_bad]
        executed = [c for c in cases if c is not None and c.status != SKIPPED]
        result.append(TestHistory(
            id=tid, timeline=timeline, runs=n, passes=passes, fails=fails, reruns=reruns,
            flips=flips, verdict=verdict, score=score,
            last_message=first_line(bad[-1]) if bad else "",
            avg_time=(sum(c.time for c in executed) / len(executed)) if executed else 0.0,
        ))
    return result


def flaky_report(runs: Sequence[Run], min_runs: int = 2, min_score: float = 0.0) -> dict:
    hist = history(runs)
    flaky = [h for h in hist if h.verdict == FLAKY and h.runs >= min_runs and h.score >= min_score]
    flaky.sort(key=lambda h: (-h.score, -h.fails, h.id))
    by_verdict: Dict[str, int] = {}
    for h in hist:
        by_verdict[h.verdict] = by_verdict.get(h.verdict, 0) + 1
    trend = []
    for r in runs:
        c = r.counts()
        trend.append({
            "run": r.name, "timestamp": r.timestamp, "total": c["total"],
            "passed": c["passed"], "failed": c["failed"] + c["error"], "skipped": c["skipped"],
            "pass_rate": round(r.pass_rate, 6), "time": round(r.total_time, 6),
        })
    return {
        "runs": [r.name for r in runs],
        "tests": len(hist),
        "verdicts": by_verdict,
        "flaky": [h.to_dict() for h in flaky],
        "broken": [h.to_dict() for h in hist if h.verdict == BROKEN],
        "regressed": [h.to_dict() for h in hist if h.verdict == REGRESSED],
        "recovered": [h.to_dict() for h in hist if h.verdict == RECOVERED],
        "trend": trend,
    }


# --------------------------------------------------------------------------
# Сравнение двух прогонов
# --------------------------------------------------------------------------


def diff_runs(base: Run, head: Run, slower_ratio: float = 1.5, slower_min: float = 0.5) -> dict:
    """Что изменилось от base к head.

    slower_ratio — во сколько раз тест должен замедлиться, slower_min — минимальный
    прирост в секундах (чтобы 1 мс → 3 мс не считалось регрессией).
    """
    b, h = base.by_id(), head.by_id()
    new_failures, still_failing, fixed, added, removed, slower, faster = [], [], [], [], [], [], []
    for tid, hc in h.items():
        bc = b.get(tid)
        if bc is None:
            added.append(hc)
            if hc.is_bad:
                new_failures.append(hc)
            continue
        if hc.is_bad and not bc.is_bad:
            new_failures.append(hc)
        elif hc.is_bad and bc.is_bad:
            still_failing.append(hc)
        elif bc.is_bad and hc.status == PASSED:
            fixed.append(hc)
        if hc.status != SKIPPED and bc.status != SKIPPED:
            delta = hc.time - bc.time
            if delta >= slower_min and (bc.time == 0 or hc.time / bc.time >= slower_ratio):
                slower.append({"id": tid, "base": round(bc.time, 6), "head": round(hc.time, 6),
                               "delta": round(delta, 6)})
            elif -delta >= slower_min and hc.time > 0 and bc.time / hc.time >= slower_ratio:
                faster.append({"id": tid, "base": round(bc.time, 6), "head": round(hc.time, 6),
                               "delta": round(delta, 6)})
    for tid, bc in b.items():
        if tid not in h:
            removed.append(bc)
    slower.sort(key=lambda d: -d["delta"])
    faster.sort(key=lambda d: d["delta"])

    def ids(cases: List[TestCase]) -> List[dict]:
        return [{"id": c.id, "status": c.status, "message": first_line(c)} for c in sorted(cases, key=lambda c: c.id)]

    bc_, hc_ = base.counts(), head.counts()
    return {
        "base": base.name,
        "head": head.name,
        "totals": {
            "base": {"total": bc_["total"], "bad": bc_["failed"] + bc_["error"], "time": round(base.total_time, 6),
                     "pass_rate": round(base.pass_rate, 6)},
            "head": {"total": hc_["total"], "bad": hc_["failed"] + hc_["error"], "time": round(head.total_time, 6),
                     "pass_rate": round(head.pass_rate, 6)},
        },
        "new_failures": ids(new_failures),
        "still_failing": ids(still_failing),
        "fixed": ids(fixed),
        "added": ids(added),
        "removed": ids(removed),
        "slower": slower,
        "faster": faster,
    }


def fmt_time(seconds: float) -> str:
    """Человекочитаемое время: 0.004 → '4 мс', 75 → '1 мин 15 с'."""
    if seconds < 1:
        return f"{seconds * 1000:.0f} мс"
    if seconds < 60:
        return f"{seconds:.2f} с"
    m, s = divmod(int(round(seconds)), 60)
    if m < 60:
        return f"{m} мин {s} с"
    hh, m = divmod(m, 60)
    return f"{hh} ч {m} мин"
