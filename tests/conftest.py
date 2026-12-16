import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


@pytest.fixture
def fx():
    def path(name: str) -> str:
        return os.path.join(FIXTURES, name)
    return path


def make_xml(cases):
    """cases: список (classname, name, status, time[, message]) → байты JUnit XML."""
    parts = ['<testsuites><testsuite name="s">']
    for item in cases:
        cls, name, status, t = item[:4]
        msg = item[4] if len(item) > 4 else "boom"
        inner = ""
        if status == "failed":
            inner = f'<failure message="{msg}" type="AssertionError">trace</failure>'
        elif status == "error":
            inner = f'<error message="{msg}" type="RuntimeError">trace</error>'
        elif status == "skipped":
            inner = "<skipped/>"
        elif status == "rerun":
            inner = '<flakyFailure message="x"/>'
        parts.append(f'<testcase classname="{cls}" name="{name}" time="{t}">{inner}</testcase>')
    parts.append("</testsuite></testsuites>")
    return "".join(parts).encode()


@pytest.fixture
def xml_file(tmp_path):
    counter = {"n": 0}

    def write(cases, name=None):
        counter["n"] += 1
        p = tmp_path / (name or f"run-{counter['n']:02d}.xml")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(make_xml(cases))
        return str(p)
    return write
