"""Командная строка junit-lens."""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

from . import __version__
from .analyze import Gate, check_gate, diff_runs, flaky_report, summarize
from .demo import generate
from .html_report import render_html
from .parser import ParseError, load_run, load_runs
from .render import (diff_markdown, diff_text, flaky_markdown, flaky_text, github_annotations,
                     summary_markdown, summary_text, to_json)
from .writer import run_to_xml

EXIT_OK, EXIT_GATE, EXIT_USAGE = 0, 1, 2


def _write(text: str, output: Optional[str]) -> None:
    if output and output != "-":
        parent = os.path.dirname(os.path.abspath(output))
        os.makedirs(parent, exist_ok=True)
        with open(output, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        print(f"Записано: {output}", file=sys.stderr)
    else:
        sys.stdout.write(text)


def _percent(value: str) -> float:
    v = float(value)
    if not 0 <= v <= 100:
        raise argparse.ArgumentTypeError("нужно число от 0 до 100")
    return v


def _positive(value: str) -> float:
    v = float(value)
    if v <= 0:
        raise argparse.ArgumentTypeError("нужно положительное число")
    return v


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="junit-lens",
        description="Анализ отчётов тестов JUnit XML: падения, медленные и нестабильные тесты, сравнение прогонов.",
    )
    p.add_argument("--version", action="version", version=f"junit-lens {__version__}")
    sub = p.add_subparsers(dest="command", metavar="команда")

    s = sub.add_parser("summary", help="сводка по одному прогону (все пути сливаются в один)")
    s.add_argument("inputs", nargs="+", help="XML-файлы, папки или шаблоны (reports/*.xml)")
    s.add_argument("-f", "--format", choices=["text", "json", "md", "github", "html"], default="text")
    s.add_argument("-o", "--output", help="куда записать (по умолчанию stdout)")
    s.add_argument("--top", type=int, default=10, help="сколько строк в топах (10)")
    s.add_argument("--fail-on", choices=["failures", "errors", "none"], default="failures",
                   help="когда выходить с кодом 1 (failures)")
    s.add_argument("--min-pass-rate", type=_percent, help="минимальная доля прошедших, %%")
    s.add_argument("--max-test-time", type=_positive, help="бюджет на один тест, секунды")
    s.add_argument("--max-total-time", type=_positive, help="бюджет на весь прогон, секунды")
    s.add_argument("--no-flaky", action="store_true", help="считать провалом тесты, прошедшие после перезапуска")

    f = sub.add_parser("flaky", help="нестабильные тесты по истории прогонов (каждый аргумент — прогон)")
    f.add_argument("runs", nargs="+", help="прогоны по порядку: файлы, папки или шаблон runs/*.xml")
    f.add_argument("-f", "--format", choices=["text", "json", "md"], default="text")
    f.add_argument("-o", "--output")
    f.add_argument("--top", type=int, default=20)
    f.add_argument("--min-runs", type=int, default=2, help="минимум прогонов с тестом (2)")
    f.add_argument("--min-score", type=float, default=0.0, help="порог оценки нестабильности 0..1")
    f.add_argument("--fail-on-flaky", action="store_true", help="код 1, если найдены нестабильные тесты")

    d = sub.add_parser("diff", help="сравнить два прогона: base → head")
    d.add_argument("base", help="базовый прогон (файл или папка)")
    d.add_argument("head", help="новый прогон (файл или папка)")
    d.add_argument("-f", "--format", choices=["text", "json", "md"], default="text")
    d.add_argument("-o", "--output")
    d.add_argument("--top", type=int, default=20)
    d.add_argument("--slower-ratio", type=_positive, default=1.5, help="во сколько раз замедлился (1.5)")
    d.add_argument("--slower-min", type=float, default=0.5, help="минимальный прирост, секунды (0.5)")
    d.add_argument("--fail-on-new", action="store_true", help="код 1, если есть новые падения")

    r = sub.add_parser("report", help="автономный HTML-отчёт; последний прогон — основной, остальные — история")
    r.add_argument("runs", nargs="+", help="прогоны по порядку (файлы, папки, шаблоны)")
    r.add_argument("-o", "--output", default="junit-report.html")
    r.add_argument("--title", help="заголовок отчёта")
    r.add_argument("--top", type=int, default=15)

    m = sub.add_parser("merge", help="слить несколько XML (шарды CI) в один файл")
    m.add_argument("inputs", nargs="+")
    m.add_argument("-o", "--output", required=True)
    m.add_argument("--name", default="merged", help="имя итогового прогона")

    g = sub.add_parser("demo", help="сгенерировать демо-историю прогонов")
    g.add_argument("-o", "--output", default="demo-runs", help="папка (demo-runs)")
    g.add_argument("-n", "--runs", type=int, default=8)
    g.add_argument("--seed", type=int, default=42)
    return p


def _cmd_summary(a: argparse.Namespace) -> int:
    run = load_run(a.inputs)
    gate = Gate(fail_on=a.fail_on, min_pass_rate=a.min_pass_rate, max_test_time=a.max_test_time,
                max_total_time=a.max_total_time, allow_flaky=not a.no_flaky)
    problems = check_gate(run, gate)
    s = summarize(run, top=a.top)
    s["gate"] = {"passed": not problems, "problems": problems}
    if a.format == "json":
        text = to_json(s)
    elif a.format == "md":
        text = summary_markdown(s, a.top)
    elif a.format == "github":
        text = github_annotations(s)
    elif a.format == "html":
        text = render_html([run], top=a.top)
    else:
        text = summary_text(s, a.top)
        if problems:
            text += "\nПроверка не пройдена:\n" + "".join(f"  ✗ {p}\n" for p in problems)
    _write(text, a.output or ("junit-report.html" if a.format == "html" else None))
    if problems and a.format not in ("text",):
        for p in problems:
            print(f"✗ {p}", file=sys.stderr)
    return EXIT_GATE if problems else EXIT_OK


def _cmd_flaky(a: argparse.Namespace) -> int:
    runs = load_runs(a.runs)
    r = flaky_report(runs, min_runs=a.min_runs, min_score=a.min_score)
    text = to_json(r) if a.format == "json" else flaky_markdown(r, a.top) if a.format == "md" else flaky_text(r, a.top)
    _write(text, a.output)
    return EXIT_GATE if (a.fail_on_flaky and r["flaky"]) else EXIT_OK


def _cmd_diff(a: argparse.Namespace) -> int:
    base, head = load_run([a.base]), load_run([a.head])
    if base.name == head.name:
        base.name, head.name = "base", "head"
    d = diff_runs(base, head, slower_ratio=a.slower_ratio, slower_min=a.slower_min)
    text = to_json(d) if a.format == "json" else diff_markdown(d, a.top) if a.format == "md" else diff_text(d, a.top)
    _write(text, a.output)
    return EXIT_GATE if (a.fail_on_new and d["new_failures"]) else EXIT_OK


def _cmd_report(a: argparse.Namespace) -> int:
    runs = load_runs(a.runs)
    _write(render_html(runs, title=a.title, top=a.top), a.output)
    return EXIT_OK


def _cmd_merge(a: argparse.Namespace) -> int:
    run = load_run(a.inputs, name=a.name)
    data = run_to_xml(run)
    parent = os.path.dirname(os.path.abspath(a.output))
    os.makedirs(parent, exist_ok=True)
    with open(a.output, "wb") as fh:
        fh.write(data)
    c = run.counts()
    print(f"Слито файлов: {len(run.sources)}, тестов: {c['total']} → {a.output}", file=sys.stderr)
    return EXIT_OK


def _cmd_demo(a: argparse.Namespace) -> int:
    paths = generate(a.output, runs=a.runs, seed=a.seed)
    print(f"Создано прогонов: {len(paths)} в {a.output}", file=sys.stderr)
    return EXIT_OK


COMMANDS = {"summary": _cmd_summary, "flaky": _cmd_flaky, "diff": _cmd_diff, "report": _cmd_report,
            "merge": _cmd_merge, "demo": _cmd_demo}


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return EXIT_USAGE
    try:
        return COMMANDS[args.command](args)
    except ParseError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except ValueError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return EXIT_USAGE
