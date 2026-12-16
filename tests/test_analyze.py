import pytest

from junit_lens.analyze import (BROKEN, FLAKY, RECOVERED, REGRESSED, STABLE, Gate, check_gate, classify,
                                cluster_failures, diff_runs, flaky_report, fmt_time, group_key, history,
                                normalize_message, slowest, summarize)
from junit_lens.model import ERROR, FAILED, PASSED, SKIPPED, Run, TestCase


def tc(name, status=PASSED, time=0.1, msg="", cls="m", typ="", reruns=0):
    return TestCase(name=name, classname=cls, status=status, time=time, message=msg, type=typ, reruns=reruns)


def run_of(name, *cases):
    return Run(name=name, cases=list(cases))


@pytest.mark.parametrize("raw,expected", [
    ("timeout after 3000ms at 0x7ffe12", "timeout after <n>ms at <hex>"),
    ("id 123e4567-e89b-12d3-a456-426614174000 missing", "id <uuid> missing"),
    ("at 2026-12-06T10:00:00Z failed", "at <ts> failed"),
    ("connect 10.0.0.5:5432 refused", "connect <ip>:<n> refused"),
    ("open /tmp/data/x.csv: denied", "open <path>: denied"),
    ("open C:\\Users\\me\\x.txt", "open <path>"),
    ("commit deadbeefcafe1234 bad", "commit <hash> bad"),
    ("  many   spaces\there ", "many spaces here"),
    ("test_1 vs v2 keeps names", "test_1 vs v2 keeps names"),
])
def test_normalize(raw, expected):
    assert normalize_message(raw) == expected


def test_normalize_truncates():
    assert normalize_message("x" * 300, limit=10) == "x" * 10 + "…"


def test_cluster_failures_groups_by_signature_and_type():
    cases = [
        tc("a", FAILED, msg="timeout after 100ms", typ="Timeout"),
        tc("b", FAILED, msg="timeout after 250ms", typ="Timeout"),
        tc("c", FAILED, msg="timeout after 250ms", typ="Other"),
        tc("d", ERROR, msg=""),
        tc("e", PASSED),
    ]
    clusters = cluster_failures(cases)
    assert [len(c.tests) for c in clusters] == [2, 1, 1]
    assert clusters[0].signature == "timeout after <n>ms" and clusters[0].type == "Timeout"
    assert any(c.signature == "(без сообщения)" and c.type == "error" for c in clusters)


def test_cluster_uses_details_when_no_message():
    c = TestCase(name="x", status=FAILED, details="\n\nFirst real line 42\nmore")
    assert cluster_failures([c])[0].example == "First real line 42"


def test_slowest_and_group_key():
    cases = [tc("a", time=1), tc("b", time=3), tc("c", time=2, cls="other")]
    assert [c.name for c in slowest(cases, 2)] == ["b", "c"]
    assert group_key(cases) == "classname"
    cases[0].suite = "S1"
    assert group_key(cases) == "suite"


def test_summarize_structure():
    run = run_of("r", tc("a"), tc("b", FAILED, msg="x"), tc("c", SKIPPED), tc("d", reruns=1))
    s = summarize(run)
    assert s["counts"]["total"] == 4 and s["pass_rate"] == pytest.approx(2 / 3)
    assert s["flaky_in_run"] == ["m::d"]
    assert len(s["failures"]) == 1 and s["clusters"][0]["count"] == 1
    assert not s["ok"]


def test_pass_rate_all_skipped_is_one():
    assert run_of("r", tc("a", SKIPPED)).pass_rate == 1.0


def test_gate_variants():
    run = run_of("r", tc("a", time=5), tc("b", FAILED), tc("c", ERROR), tc("d", reruns=2))
    assert check_gate(run, Gate()) == ["упало тестов: 2"]
    assert check_gate(run, Gate(fail_on="errors")) == ["тестов с ошибкой (error): 1"]
    assert check_gate(run, Gate(fail_on="none")) == []
    probs = check_gate(run, Gate(fail_on="none", min_pass_rate=60, max_test_time=1, max_total_time=2,
                                 allow_flaky=False))
    assert len(probs) == 4
    assert any("доля прошедших 50.0%" in p for p in probs)
    assert any("m::a" in p for p in probs)
    assert check_gate(run, Gate(fail_on="none", min_pass_rate=50)) == []


@pytest.mark.parametrize("outcomes,verdict", [
    ("", STABLE), ("PPPP", STABLE), ("FFF", BROKEN), ("PPFF", REGRESSED), ("FFPP", RECOVERED),
    ("PFP", FLAKY), ("PRP", FLAKY), ("F", BROKEN),
])
def test_classify(outcomes, verdict):
    assert classify(outcomes) == verdict


def test_history_timeline_and_scores():
    runs = [
        run_of("1", tc("x"), tc("y", FAILED), tc("z", SKIPPED)),
        run_of("2", tc("x", FAILED), tc("y", FAILED), tc("w")),
        run_of("3", tc("x"), tc("y", reruns=1), tc("z")),
    ]
    hist = {h.id: h for h in history(runs)}
    assert hist["m::x"].timeline == "PFP" and hist["m::x"].verdict == FLAKY and hist["m::x"].flips == 2
    assert hist["m::y"].timeline == "FFR" and hist["m::y"].verdict == FLAKY and hist["m::y"].reruns == 1
    assert hist["m::z"].timeline == "S-P" and hist["m::z"].verdict == STABLE and hist["m::z"].runs == 1
    assert hist["m::w"].timeline == "-P-"
    assert 0 < hist["m::x"].score <= 1
    assert hist["m::x"].last_message == "" or isinstance(hist["m::x"].last_message, str)
    # оценка растёт с числом прогонов (поправка на малую выборку)
    many = [run_of(str(i), tc("x", FAILED if i % 2 else PASSED)) for i in range(10)]
    assert history(many)[0].score == pytest.approx(1.0)


def test_flaky_report_filters_and_trend():
    runs = [run_of(str(i), tc("x", FAILED if i == 1 else PASSED, msg="boom"), tc("y")) for i in range(5)]
    r = flaky_report(runs)
    assert [h["id"] for h in r["flaky"]] == ["m::x"]
    assert r["flaky"][0]["last_message"] == "boom"
    assert r["verdicts"] == {FLAKY: 1, STABLE: 1}
    assert len(r["trend"]) == 5 and r["trend"][1]["failed"] == 1
    assert flaky_report(runs, min_runs=6)["flaky"] == []
    assert flaky_report(runs, min_score=0.99)["flaky"] == []


def test_diff_runs_categories():
    base = run_of("b", tc("same"), tc("broke"), tc("fixed", FAILED), tc("still", FAILED), tc("gone"),
                  tc("slow", time=1.0), tc("fast", time=3.0), tc("tiny", time=0.001))
    head = run_of("h", tc("same"), tc("broke", FAILED, msg="oops"), tc("fixed"), tc("still", ERROR),
                  tc("new"), tc("newbad", FAILED), tc("slow", time=2.0), tc("fast", time=1.0),
                  tc("tiny", time=0.01))
    d = diff_runs(base, head)
    ids = lambda key: [x["id"] for x in d[key]]  # noqa: E731
    assert ids("new_failures") == ["m::broke", "m::newbad"]
    assert d["new_failures"][0]["message"] == "oops"
    assert ids("still_failing") == ["m::still"]
    assert ids("fixed") == ["m::fixed"]
    assert ids("added") == ["m::new", "m::newbad"]
    assert ids("removed") == ["m::gone"]
    assert ids("slower") == ["m::slow"]  # tiny: ×10, но прирост < 0.5 с
    assert ids("faster") == ["m::fast"]
    assert d["totals"]["base"]["bad"] == 2 and d["totals"]["head"]["bad"] == 3


def test_diff_skipped_not_compared_for_time():
    d = diff_runs(run_of("b", tc("s", SKIPPED, time=0)), run_of("h", tc("s", time=9)))
    assert d["slower"] == [] and d["fixed"] == []


@pytest.mark.parametrize("sec,text", [(0.004, "4 мс"), (1.5, "1.50 с"), (75, "1 мин 15 с"), (3725, "1 ч 2 мин")])
def test_fmt_time(sec, text):
    assert fmt_time(sec) == text
