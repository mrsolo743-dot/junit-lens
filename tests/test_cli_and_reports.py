import json
import os
import re
import subprocess
import sys

import pytest

from junit_lens.cli import main
from junit_lens.demo import generate
from junit_lens.html_report import build_payload, render_html
from junit_lens.model import FAILED, Run, TestCase
from junit_lens.parser import load_run, load_runs
from junit_lens.render import github_annotations, summary_markdown, summary_text
from junit_lens.analyze import summarize
from junit_lens.writer import run_to_xml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    generate(str(d), runs=8, seed=42)
    return d


def test_demo_is_deterministic(tmp_path):
    a = generate(str(tmp_path / "a"), runs=3, seed=7)
    b = generate(str(tmp_path / "b"), runs=3, seed=7)
    assert [open(x, "rb").read() for x in a] == [open(x, "rb").read() for x in b]
    with pytest.raises(ValueError):
        generate(str(tmp_path / "c"), runs=0)


def test_demo_contains_designed_scenarios(demo_dir):
    from junit_lens.analyze import flaky_report
    r = flaky_report(load_runs([str(demo_dir)]))
    flaky_ids = {h["id"] for h in r["flaky"]}
    assert "tests.test_api::test_rate_limit" in flaky_ids  # перезапуски
    assert "tests.test_search::test_suggestions" in flaky_ids
    assert any(h["id"] == "tests.test_cart::test_total_with_tax" for h in r["regressed"])
    assert any(h["id"] == "tests.test_catalog::test_image_thumbnails" for h in r["recovered"])
    last = summarize(load_run([str(demo_dir / "run-08.xml")]))
    assert last["clusters"][0]["count"] == 4  # «упала база» склеилась в одну причину


def test_summary_exit_codes(demo_dir, capsys):
    assert main(["summary", str(demo_dir / "run-08.xml")]) == 1
    out = capsys.readouterr().out
    assert "УПАЛО ТЕСТОВ: 5" in out and "Проверка не пройдена" in out
    assert main(["summary", str(demo_dir / "run-08.xml"), "--fail-on", "none"]) == 0
    assert main(["summary", str(demo_dir / "run-05.xml")]) == 0  # в 5-м прогоне всё зелёное
    assert main(["summary", str(demo_dir / "run-05.xml"), "--no-flaky"]) == 1  # rate_limit перезапускался


def test_summary_json_has_gate(demo_dir, capsys):
    main(["summary", str(demo_dir / "run-08.xml"), "-f", "json", "--fail-on", "none", "--min-pass-rate", "95"])
    data = json.loads(capsys.readouterr().out)
    assert data["gate"]["passed"] is False
    assert data["counts"]["total"] == 51


def test_summary_writes_file(demo_dir, tmp_path, capsys):
    out = tmp_path / "deep" / "s.md"
    main(["summary", str(demo_dir / "run-08.xml"), "-f", "md", "-o", str(out), "--fail-on", "none"])
    assert out.read_text(encoding="utf-8").startswith("### ❌ Упало тестов: 5")
    assert "Записано" in capsys.readouterr().err


def test_flaky_command(demo_dir, capsys):
    assert main(["flaky", str(demo_dir)]) == 0
    out = capsys.readouterr().out
    assert "история 8 прогонов" in out and "FPPFPFPP" in out
    assert main(["flaky", str(demo_dir / "run-*.xml"), "--fail-on-flaky"]) == 1
    capsys.readouterr()
    main(["flaky", str(demo_dir), "-f", "json"])
    assert len(json.loads(capsys.readouterr().out)["runs"]) == 8
    main(["flaky", str(demo_dir), "-f", "md"])
    assert "| Оценка |" in capsys.readouterr().out


def test_diff_command(demo_dir, capsys):
    a, b = str(demo_dir / "run-07.xml"), str(demo_dir / "run-08.xml")
    assert main(["diff", a, b]) == 0
    out = capsys.readouterr().out
    assert "Новые падения (4)" in out and "Замедлились" in out
    assert main(["diff", a, b, "--fail-on-new"]) == 1
    capsys.readouterr()
    main(["diff", a, b, "-f", "md"])
    assert "❌ Есть новые падения" in capsys.readouterr().out
    main(["diff", a, a, "-f", "json"])
    data = json.loads(capsys.readouterr().out)
    assert data["base"] == "base" and data["new_failures"] == []
    main(["diff", a, a])
    assert "Изменений нет" in capsys.readouterr().out


def test_report_and_merge(demo_dir, tmp_path):
    html = tmp_path / "r.html"
    assert main(["report", str(demo_dir), "-o", str(html), "--title", "Мой <отчёт>"]) == 0
    text = html.read_text(encoding="utf-8")
    assert "<title>Мой &lt;отчёт&gt;</title>" in text
    merged = tmp_path / "m.xml"
    assert main(["merge", str(demo_dir / "run-01.xml"), str(demo_dir / "run-08.xml"), "-o", str(merged)]) == 0
    run = load_run([str(merged)])
    assert run.counts()["total"] == 51  # одинаковые тесты слились
    assert main(["summary", str(demo_dir / "run-08.xml"), "-f", "html", "-o", str(tmp_path / "s.html"),
                 "--fail-on", "none"]) == 0


def test_bad_input_exit_2(tmp_path, capsys):
    bad = tmp_path / "bad.xml"
    bad.write_text("<nope")
    assert main(["summary", str(bad)]) == 2
    assert "Ошибка" in capsys.readouterr().err
    assert main([]) == 2


def test_writer_roundtrip_keeps_everything():
    run = Run(name="r", cases=[
        TestCase(name="a", classname="c", suite="S", file="f.py", line=3, time=0.5, status=FAILED,
                 message="m", type="T", details="d", stdout="o", stderr="e"),
        TestCase(name="b", classname="c", suite="S", status="skipped", message="why"),
        TestCase(name="r", classname="c", suite="S2", reruns=2),
    ])
    from junit_lens.parser import parse_bytes
    back = parse_bytes(run_to_xml(run)).by_id()
    a = back["c::a"]
    assert (a.status, a.message, a.type, a.details, a.stdout, a.stderr, a.file, a.line) == \
        (FAILED, "m", "T", "d", "o", "e", "f.py", 3)
    assert back["c::b"].status == "skipped" and back["c::b"].message == "why"
    assert back["c::r"].flaky_in_run and back["c::r"].reruns == 2


def test_github_annotations_escaping():
    run = Run(name="r", cases=[TestCase(name="t,1", classname="a:b", file="x,y.py", line=7, status=FAILED,
                                        message="100% bad\nsecond line")])
    out = github_annotations(summarize(run))
    first = out.splitlines()[0]
    assert first.startswith("::error file=x%2Cy.py,line=7,title=a%3Ab%3A%3At%2C1::")
    assert "100%25 bad" in first and "\n" not in first.split("::", 2)[2]


def test_text_and_markdown_escape_pipes():
    run = Run(name="r", cases=[TestCase(name="t", status=FAILED, message="a | b `c`")])
    md = summary_markdown(summarize(run))
    assert "a \\| b 'c'" in md
    assert "a | b" in summary_text(summarize(run))


def test_html_payload_is_script_safe():
    evil = "</script><script>alert(1)</script>& "
    run = Run(name="r", cases=[TestCase(name=evil, status=FAILED, message=evil, details="x" * 10000)])
    html = render_html([run])
    body = html.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
    assert "<" not in body and "&" not in body
    assert html.count("</script>") == 2
    payload = build_payload([run])
    assert len(payload["tests"][0]["details"]) == 4000
    assert payload["history"] is None


def test_python_m_entrypoint(demo_dir):
    res = subprocess.run([sys.executable, "-m", "junit_lens", "summary", str(demo_dir / "run-05.xml")],
                         cwd=ROOT, capture_output=True)
    assert res.returncode == 0
    assert "ВСЕ ТЕСТЫ ПРОШЛИ" in res.stdout.decode("utf-8")
    ver = subprocess.run([sys.executable, "-m", "junit_lens", "--version"], cwd=ROOT, capture_output=True)
    assert re.match(rb"junit-lens \d+\.\d+\.\d+", ver.stdout)
