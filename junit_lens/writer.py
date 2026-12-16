"""Запись прогона обратно в JUnit XML (команда merge)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Dict, List

from .model import ERROR, FAILED, SKIPPED, Run, TestCase


def run_to_xml(run: Run) -> bytes:
    root = ET.Element("testsuites", {"name": run.name})
    suites: Dict[str, List[TestCase]] = {}
    for c in run.cases:
        suites.setdefault(c.suite or "default", []).append(c)
    counts = run.counts()
    root.set("tests", str(counts["total"]))
    root.set("failures", str(counts[FAILED]))
    root.set("errors", str(counts[ERROR]))
    root.set("skipped", str(counts[SKIPPED]))
    root.set("time", f"{run.total_time:.3f}")
    if run.timestamp:
        root.set("timestamp", run.timestamp)
    for name, cases in suites.items():
        s = ET.SubElement(root, "testsuite", {
            "name": name,
            "tests": str(len(cases)),
            "failures": str(sum(1 for c in cases if c.status == FAILED)),
            "errors": str(sum(1 for c in cases if c.status == ERROR)),
            "skipped": str(sum(1 for c in cases if c.status == SKIPPED)),
            "time": f"{sum(c.time for c in cases):.3f}",
        })
        for c in cases:
            attrs = {"name": c.name, "classname": c.classname, "time": f"{c.time:.3f}"}
            if c.file:
                attrs["file"] = c.file
            if c.line is not None:
                attrs["line"] = str(c.line)
            tc = ET.SubElement(s, "testcase", attrs)
            if c.status in (FAILED, ERROR):
                f = ET.SubElement(tc, "failure" if c.status == FAILED else "error",
                                  {"message": c.message, "type": c.type})
                f.text = c.details
            elif c.status == SKIPPED:
                ET.SubElement(tc, "skipped", {"message": c.message})
            # Перезапуски сохраняем в стиле Maven Surefire.
            tag = "flakyFailure" if c.status not in (FAILED, ERROR) else "rerunFailure"
            for _ in range(c.reruns):
                ET.SubElement(tc, tag, {"message": "перезапуск"})
            if c.stdout:
                ET.SubElement(tc, "system-out").text = c.stdout
            if c.stderr:
                ET.SubElement(tc, "system-err").text = c.stderr
    ET.indent(root)
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="utf-8")
