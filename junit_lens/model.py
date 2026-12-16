"""Модель данных: тест-кейс, прогон и вспомогательные функции."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

PASSED = "passed"
FAILED = "failed"
ERROR = "error"
SKIPPED = "skipped"

STATUSES = (PASSED, FAILED, ERROR, SKIPPED)
BAD = (FAILED, ERROR)


@dataclass
class TestCase:
    """Один результат теста из JUnit XML."""

    name: str
    classname: str = ""
    suite: str = ""
    file: str = ""
    line: Optional[int] = None
    time: float = 0.0
    status: str = PASSED
    message: str = ""
    type: str = ""
    details: str = ""
    stdout: str = ""
    stderr: str = ""
    # Сколько раз тест перезапускался внутри прогона и падал до финального результата
    # (surefire <flakyFailure>/<rerunFailure>, дубли кейса при ретраях).
    reruns: int = 0

    __test__ = False  # чтобы pytest не принял класс за тест

    @property
    def id(self) -> str:
        prefix = self.classname or self.suite or self.file
        return f"{prefix}::{self.name}" if prefix else self.name

    @property
    def is_bad(self) -> bool:
        return self.status in BAD

    @property
    def flaky_in_run(self) -> bool:
        """Тест падал при перезапусках, но в итоге прошёл."""
        return self.reruns > 0 and self.status == PASSED

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "classname": self.classname,
            "suite": self.suite,
            "file": self.file,
            "line": self.line,
            "time": round(self.time, 6),
            "status": self.status,
            "message": self.message,
            "type": self.type,
            "details": self.details,
            "reruns": self.reruns,
        }


@dataclass
class Run:
    """Один прогон тестов: один или несколько XML-файлов, слитых вместе."""

    name: str
    cases: List[TestCase] = field(default_factory=list)
    sources: List[str] = field(default_factory=list)
    timestamp: str = ""
    # Время, заявленное в атрибутах testsuite (сумма по корневым сьютам).
    reported_time: Optional[float] = None
    warnings: List[str] = field(default_factory=list)

    def by_id(self) -> Dict[str, TestCase]:
        return {c.id: c for c in self.cases}

    def counts(self) -> Dict[str, int]:
        result = {s: 0 for s in STATUSES}
        for c in self.cases:
            result[c.status] += 1
        result["total"] = len(self.cases)
        return result

    @property
    def total_time(self) -> float:
        if self.reported_time is not None:
            return self.reported_time
        return sum(c.time for c in self.cases)

    @property
    def pass_rate(self) -> float:
        """Доля прошедших среди выполненных (пропущенные не считаются)."""
        counts = self.counts()
        executed = counts["total"] - counts[SKIPPED]
        if executed == 0:
            return 1.0
        return counts[PASSED] / executed

    @property
    def ok(self) -> bool:
        return not any(c.is_bad for c in self.cases)
