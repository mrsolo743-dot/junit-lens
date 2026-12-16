import pytest

from junit_lens.model import ERROR, FAILED, PASSED, SKIPPED, TestCase
from junit_lens.parser import ParseError, expand, load_run, load_runs, merge_duplicates, parse_bytes, parse_time


@pytest.mark.parametrize("raw,expected", [
    ("1.5", 1.5), ("0", 0.0), ("1,234.5", 1234.5), (".25", 0.25), ("250ms", 0.25), ("2s", 2.0),
    (" 3 ", 3.0), ("bad", None), ("", None), (None, None), ("-1", None),
])
def test_parse_time(raw, expected):
    assert parse_time(raw) == expected


def test_pytest_report(fx):
    run = load_run([fx("pytest_basic.xml")])
    assert run.name == "pytest_basic"
    c = run.counts()
    assert (c["total"], c[PASSED], c[FAILED], c[ERROR], c[SKIPPED]) == (5, 2, 1, 1, 1)
    assert run.reported_time == pytest.approx(1.25)
    assert run.timestamp == "2026-12-06T10:00:00"
    div = run.by_id()["tests.test_math::test_div"]
    assert div.status == FAILED
    assert div.message == "assert 2 == 3"
    assert div.type == "AssertionError"
    assert "E   assert 2 == 3" in div.details
    assert div.file == "tests/test_math.py" and div.line == 8
    log = run.by_id()["tests.test_io::test_log"]
    assert log.stdout == "hello stdout" and log.stderr == "warn stderr"
    skip = run.by_id()["tests.test_io::test_write"]
    assert skip.message == "needs network"


def test_jest_report_message_from_body(fx):
    run = load_run([fx("jest.xml")])
    assert run.counts()["total"] == 3
    bad = [c for c in run.cases if c.is_bad][0]
    assert bad.message == "Error: expect(received).toBe(expected)"
    assert bad.suite == "Cart"
    assert run.reported_time == pytest.approx(2.5)


def test_surefire_reruns_and_commas(fx):
    run = load_run([fx("surefire.xml")])
    cases = run.by_id()
    assert cases["com.shop.OrderServiceTest::createsOrder"].time == pytest.approx(1234.5)
    retry = cases["com.shop.OrderServiceTest::retriesPayment"]
    assert retry.status == PASSED and retry.reruns == 2 and retry.flaky_in_run
    cancel = cases["com.shop.OrderServiceTest::cancels"]
    assert cancel.status == FAILED and cancel.reruns == 1 and not cancel.flaky_in_run
    assert cancel.message == "expected:<CANCELLED> but was:<NEW>"


def test_nested_suites_namespaces_status_attr(fx):
    run = load_run([fx("nested_ns.xml")])
    ids = run.by_id()
    assert set(ids) == {"Inner::works", "Inner::disabled", "Outer::top"}
    assert ids["Inner::works"].suite == "inner"
    assert ids["Inner::works"].file == "spec/inner_spec.rb"
    assert ids["Inner::disabled"].status == SKIPPED
    assert ids["Outer::top"].suite == "outer"
    assert run.warnings and "bad" in run.warnings[0]
    assert run.reported_time is None


def test_error_beats_failure():
    data = b'<testsuite><testcase name="t"><failure message="f"/><error message="e"/></testcase></testsuite>'
    c = parse_bytes(data).cases[0]
    assert c.status == ERROR and c.message == "e"


def test_rejects_entities():
    data = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><testsuite/>'
    with pytest.raises(ParseError, match="ENTITY"):
        parse_bytes(data, "bomb.xml")


def test_rejects_non_xml_and_wrong_root():
    with pytest.raises(ParseError, match="не XML"):
        parse_bytes(b"not xml at all", "x.xml")
    with pytest.raises(ParseError, match="корневой"):
        parse_bytes(b"<html/>", "x.xml")


def test_missing_file_and_empty_dir(tmp_path):
    with pytest.raises(ParseError):
        load_run([str(tmp_path / "nope.xml")])
    with pytest.raises(ParseError, match="не найдены"):
        load_run([str(tmp_path)])


def test_case_without_name_and_id():
    c = parse_bytes(b'<testsuite name="S"><testcase/></testsuite>').cases[0]
    assert c.name == "(без имени)" and c.id == "S::(без имени)"
    assert TestCase(name="x").id == "x"


def test_merge_duplicates_retry_passed():
    a = TestCase(name="t", classname="c", status=FAILED, time=1)
    b = TestCase(name="t", classname="c", status=PASSED, time=2)
    merged = merge_duplicates([a, b])
    assert len(merged) == 1
    assert merged[0].status == PASSED and merged[0].reruns == 1 and merged[0].time == 3


def test_merge_duplicates_all_failed():
    a = TestCase(name="t", status=FAILED, message="first")
    b = TestCase(name="t", status=ERROR, message="second")
    merged = merge_duplicates([a, b])
    assert merged[0].status == ERROR and merged[0].message == "second" and merged[0].reruns == 1


def test_load_run_merges_shards_and_sums_time(xml_file):
    a = xml_file([("m", "a", "passed", 1)])
    b = xml_file([("m", "b", "failed", 2)])
    run = load_run([a, b])
    assert run.name == "merged" and run.counts()["total"] == 2
    assert run.total_time == pytest.approx(3)  # нет атрибута time у сьютов → сумма тестов


def test_expand_dir_and_glob(tmp_path, xml_file):
    xml_file([("m", "a", "passed", 1)], "sub/one.xml")
    xml_file([("m", "b", "passed", 1)], "two.xml")
    (tmp_path / "notes.txt").write_text("x")
    assert len(expand(str(tmp_path))) == 2
    assert len(expand(str(tmp_path / "*.xml"))) == 1
    assert len(expand(str(tmp_path / "**" / "*.xml"))) == 2


def test_load_runs_history_dir_and_unique_names(tmp_path, xml_file):
    xml_file([("m", "a", "passed", 1)], "h/r1.xml")
    xml_file([("m", "a", "failed", 1)], "h/r2/shard1.xml")
    xml_file([("m", "b", "passed", 1)], "h/r2/shard2.xml")
    runs = load_runs([str(tmp_path / "h")])
    assert [r.name for r in runs] == ["r1", "r2"]
    assert runs[1].counts()["total"] == 2
    same = load_runs([str(tmp_path / "h" / "r1.xml"), str(tmp_path / "h" / "r1.xml")])
    assert [r.name for r in same] == ["r1", "r1#2"]


def test_load_runs_empty_history_dir(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ParseError, match="пуста"):
        load_runs([str(tmp_path / "empty")])
