"""Разбор JUnit XML (pytest, Jest, Maven Surefire, Gradle, go-junit-report и др.)."""

from __future__ import annotations

import glob
import os
import re
import xml.etree.ElementTree as ET
from typing import Iterable, List, Optional

from .model import ERROR, FAILED, PASSED, SKIPPED, Run, TestCase


class ParseError(Exception):
    """Файл не является корректным JUnit XML."""


_ENTITY_RE = re.compile(rb"<!ENTITY", re.IGNORECASE)
_TIME_RE = re.compile(r"^\s*([0-9][0-9,]*(?:\.[0-9]+)?|\.[0-9]+)\s*(ms|s)?\s*$")

# Повторные попытки внутри одного прогона (Maven Surefire / Gradle).
_RERUN_TAGS = ("flakyFailure", "flakyError", "rerunFailure", "rerunError")


def parse_time(value: Optional[str]) -> Optional[float]:
    """'1.5' → 1.5, '1,234.5' → 1234.5, '250ms' → 0.25. Мусор → None."""
    if value is None:
        return None
    m = _TIME_RE.match(value)
    if not m:
        return None
    number = float(m.group(1).replace(",", ""))
    if m.group(2) == "ms":
        number /= 1000.0
    return number


def _text(elem: Optional[ET.Element]) -> str:
    if elem is None:
        return ""
    return (elem.text or "").strip()


def _local(tag: str) -> str:
    """Отбрасывает пространство имён: '{ns}testcase' → 'testcase'."""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _child(elem: ET.Element, name: str) -> Optional[ET.Element]:
    for ch in elem:
        if _local(ch.tag) == name:
            return ch
    return None


def _parse_case(elem: ET.Element, suite: str, suite_file: str, warnings: List[str]) -> TestCase:
    name = elem.get("name") or "(без имени)"
    classname = elem.get("classname") or elem.get("class") or ""
    case = TestCase(name=name, classname=classname, suite=suite)
    case.file = elem.get("file") or suite_file or ""
    line = elem.get("line")
    if line and line.strip().isdigit():
        case.line = int(line)
    t = parse_time(elem.get("time"))
    if elem.get("time") is not None and t is None:
        warnings.append(f"некорректное время {elem.get('time')!r} у теста {case.id}")
    case.time = t or 0.0

    for ch in elem:
        tag = _local(ch.tag)
        if tag in ("failure", "error"):
            # Если встретились и failure, и error, «error» важнее.
            if case.status != ERROR:
                case.status = FAILED if tag == "failure" else ERROR
                case.message = (ch.get("message") or "").strip()
                case.type = (ch.get("type") or "").strip()
                case.details = _text(ch)
        elif tag == "skipped" and case.status == PASSED:
            case.status = SKIPPED
            case.message = (ch.get("message") or _text(ch)).strip()
            case.type = (ch.get("type") or "").strip()
        elif tag in _RERUN_TAGS:
            case.reruns += 1
        elif tag == "system-out":
            case.stdout = _text(ch)
        elif tag == "system-err":
            case.stderr = _text(ch)
    # Некоторые генераторы пишут статус атрибутом (например, status="skipped").
    status_attr = (elem.get("status") or "").lower()
    if case.status == PASSED and status_attr in ("skipped", "disabled", "notrun"):
        case.status = SKIPPED
    if not case.message and case.is_bad and case.details:
        case.message = case.details.splitlines()[0].strip()
    return case


def _walk_suite(elem: ET.Element, out: List[TestCase], warnings: List[str], parent: str = "") -> None:
    name = elem.get("name") or parent
    suite_file = elem.get("file") or ""
    for ch in elem:
        tag = _local(ch.tag)
        if tag == "testcase":
            out.append(_parse_case(ch, name, suite_file, warnings))
        elif tag == "testsuite":
            _walk_suite(ch, out, warnings, name)


def parse_bytes(data: bytes, source: str = "<bytes>") -> Run:
    """Разбирает содержимое одного XML-файла в Run."""
    if _ENTITY_RE.search(data[:65536]):
        raise ParseError(f"{source}: объявления <!ENTITY> запрещены (защита от XML-бомб)")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ParseError(f"{source}: не XML ({exc})") from None
    tag = _local(root.tag)
    run = Run(name=_run_name(source), sources=[source])
    cases: List[TestCase] = []
    if tag == "testsuites":
        suites = [ch for ch in root if _local(ch.tag) == "testsuite"]
        for s in suites:
            _walk_suite(s, cases, run.warnings)
        run.reported_time = parse_time(root.get("time"))
        if run.reported_time is None and suites:
            times = [parse_time(s.get("time")) for s in suites]
            if all(t is not None for t in times):
                run.reported_time = sum(times)  # type: ignore[arg-type]
        run.timestamp = root.get("timestamp") or (suites[0].get("timestamp", "") if suites else "")
    elif tag == "testsuite":
        _walk_suite(root, cases, run.warnings)
        run.reported_time = parse_time(root.get("time"))
        run.timestamp = root.get("timestamp") or ""
    else:
        raise ParseError(f"{source}: корневой элемент <{tag}>, ожидался <testsuites> или <testsuite>")
    run.cases = merge_duplicates(cases)
    return run


def merge_duplicates(cases: Iterable[TestCase]) -> List[TestCase]:
    """Сливает повторы одного теста (ретраи) в один результат.

    Если хотя бы одна попытка прошла — тест прошёл, а упавшие попытки
    считаются перезапусками (flaky внутри прогона). Если все упали —
    результат последней попытки.
    """
    order: List[str] = []
    groups: dict = {}
    for c in cases:
        if c.id not in groups:
            order.append(c.id)
            groups[c.id] = []
        groups[c.id].append(c)
    result: List[TestCase] = []
    for key in order:
        attempts = groups[key]
        if len(attempts) == 1:
            result.append(attempts[0])
            continue
        passed = [a for a in attempts if a.status == PASSED]
        bad = [a for a in attempts if a.is_bad]
        if passed:
            final = passed[-1]
            final.reruns += len(bad) + sum(a.reruns for a in bad)
        else:
            final = attempts[-1]
            final.reruns += len(attempts) - 1
        final.time = sum(a.time for a in attempts)
        result.append(final)
    return result


def _run_name(path: str) -> str:
    base = os.path.basename(path.rstrip("/\\")) or path
    return base[:-4] if base.lower().endswith(".xml") else base


def expand(path: str) -> List[str]:
    """Файл → [файл]; папка → все *.xml внутри (рекурсивно); шаблон → совпадения."""
    if os.path.isdir(path):
        found = []
        for dirpath, _dirs, files in os.walk(path):
            for f in files:
                if f.lower().endswith(".xml"):
                    found.append(os.path.join(dirpath, f))
        return sorted(found)
    if any(ch in path for ch in "*?["):
        return sorted(p for p in glob.glob(path, recursive=True) if os.path.isfile(p))
    return [path]


def load_run(paths: Iterable[str], name: Optional[str] = None) -> Run:
    """Загружает и сливает в один прогон все XML по путям (файлы, папки, шаблоны)."""
    paths = list(paths)
    files: List[str] = []
    for p in paths:
        expanded = expand(p)
        if not expanded:
            raise ParseError(f"{p}: XML-файлы не найдены")
        files.extend(expanded)
    merged = Run(name=name or (_run_name(paths[0]) if len(paths) == 1 else "merged"))
    total_time = 0.0
    time_known = True
    all_cases: List[TestCase] = []
    for f in files:
        try:
            with open(f, "rb") as fh:
                data = fh.read()
        except OSError as exc:
            raise ParseError(f"{f}: не удалось прочитать ({exc.strerror})") from None
        part = parse_bytes(data, f)
        all_cases.extend(part.cases)
        merged.sources.append(f)
        merged.warnings.extend(part.warnings)
        if not merged.timestamp and part.timestamp:
            merged.timestamp = part.timestamp
        if part.reported_time is None:
            time_known = False
        else:
            total_time += part.reported_time
    merged.cases = merge_duplicates(all_cases)
    merged.reported_time = total_time if (time_known and files) else None
    return merged


def split_history_dir(path: str) -> List[str]:
    """Папка истории → список прогонов: каждый *.xml и каждая подпапка внутри — отдельный прогон."""
    entries = []
    for name in sorted(os.listdir(path)):
        full = os.path.join(path, name)
        if os.path.isdir(full) and expand(full):
            entries.append(full)
        elif os.path.isfile(full) and name.lower().endswith(".xml"):
            entries.append(full)
    return entries


def load_runs(inputs: Iterable[str]) -> List[Run]:
    """Каждый аргумент — отдельный прогон (файл или папка с XML).

    Шаблон с * раскрывается в несколько прогонов, по одному на файл.
    Если передана ровно одна папка, она считается папкой истории:
    каждый XML-файл и каждая подпапка в ней — отдельный прогон (по алфавиту).
    Имена прогонов делаются уникальными.
    """
    inputs = list(inputs)
    if len(inputs) == 1 and os.path.isdir(inputs[0]):
        inputs = split_history_dir(inputs[0])
        if not inputs:
            raise ParseError("папка истории пуста: нет XML-файлов и подпапок с ними")
    runs: List[Run] = []
    for inp in inputs:
        if any(ch in inp for ch in "*?[") and not os.path.isdir(inp):
            matched = expand(inp)
            if not matched:
                raise ParseError(f"{inp}: XML-файлы не найдены")
            for m in matched:
                runs.append(load_run([m]))
        else:
            runs.append(load_run([inp]))
    seen: dict = {}
    for r in runs:
        if r.name in seen:
            seen[r.name] += 1
            r.name = f"{r.name}#{seen[r.name]}"
        else:
            seen[r.name] = 1
    return runs
