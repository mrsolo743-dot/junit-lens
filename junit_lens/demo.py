"""Генератор демо-истории прогонов вымышленного интернет-магазина.

В истории специально есть: нестабильные тесты, тест с перезапуском (Surefire-стиль),
сломавшийся тест, починенный тест, «упавшая база» в последнем прогоне
(несколько падений с одной причиной), медленные и пропущенные тесты.
"""

from __future__ import annotations

import datetime as _dt
import os
import random
import xml.etree.ElementTree as ET
from typing import List

MODULES = {
    "tests/test_cart.py": ["add_item", "remove_item", "update_quantity", "empty_cart", "apply_coupon",
                           "coupon_expired", "total_with_tax", "max_items_limit", "merge_guest_cart"],
    "tests/test_checkout.py": ["create_order", "payment_success", "payment_declined", "address_validation",
                               "shipping_options", "invoice_pdf", "order_email", "idempotency_key"],
    "tests/test_catalog.py": ["list_products", "filter_by_price", "sort_by_rating", "product_page",
                              "out_of_stock_badge", "pagination", "category_tree", "image_thumbnails"],
    "tests/test_search.py": ["exact_match", "typo_tolerance", "cyrillic_query", "empty_query",
                             "facets", "suggestions", "highlighting"],
    "tests/test_auth.py": ["login_ok", "login_wrong_password", "lockout_after_5_attempts", "logout",
                           "password_reset_email", "oauth_google", "session_expiry"],
    "tests/test_orders.py": ["list_orders", "order_details", "cancel_order", "refund_partial",
                             "refund_full", "order_history_export"],
    "tests/test_api.py": ["health", "rate_limit", "cors_headers", "openapi_schema", "graphql_products",
                          "webhook_signature"],
}

FLAKY = {"tests/test_search.py::suggestions": 0.35, "tests/test_checkout.py::order_email": 0.3}
RERUN = "tests/test_api.py::rate_limit"
REGRESS = ("tests/test_cart.py::total_with_tax", 5)  # ломается начиная с прогона №6
RECOVER = ("tests/test_catalog.py::image_thumbnails", 3)  # падает в первых 3 прогонах
SKIPPED = {"tests/test_auth.py::oauth_google": "нет учётных данных Google в CI",
           "tests/test_orders.py::order_history_export": "фича выключена флагом"}
SLOW = {"tests/test_checkout.py::invoice_pdf": 2.4, "tests/test_search.py::typo_tolerance": 1.6,
        "tests/test_orders.py::order_history_export": 3.1, "tests/test_api.py::openapi_schema": 0.9}
DB_DOWN = ["list_orders", "order_details", "cancel_order", "refund_partial"]


def _tb(file: str, line: int, exc: str, msg: str) -> str:
    return (f"{file}:{line}: in test\n    result = call_under_test()\n"
            f"src/shop/core.py:{100 + line % 50}: in call_under_test\n    raise {exc}({msg!r})\nE   {exc}: {msg}")


def make_run(index: int, total_runs: int, rng: random.Random, started: _dt.datetime) -> bytes:
    root = ET.Element("testsuites")
    suite = ET.SubElement(root, "testsuite", {"name": "pytest", "timestamp": started.isoformat(timespec="seconds"),
                                              "hostname": "ci-runner"})
    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    total_time = 0.0
    last = index == total_runs - 1
    for file, names in MODULES.items():
        module = file[:-3].replace("/", ".")
        for n, short in enumerate(names):
            name = f"test_{short}"
            key = f"{file}::{short}"
            line = 10 + n * 12
            base = SLOW.get(key, rng.uniform(0.004, 0.12))
            t = base * rng.uniform(0.85, 1.2)
            if key == "tests/test_search.py::typo_tolerance" and last:
                t *= 2.8  # замедлился в последнем прогоне
            tc = ET.SubElement(suite, "testcase", {"classname": module, "name": name, "file": file,
                                                   "line": str(line)})
            counts["tests"] += 1
            if key in SKIPPED:
                ET.SubElement(tc, "skipped", {"type": "pytest.skip", "message": SKIPPED[key]})
                counts["skipped"] += 1
                t = 0.0
            elif key in FLAKY and rng.random() < FLAKY[key]:
                msg = (f"TimeoutError: suggestions service did not answer in {rng.choice([500, 750, 1000])}ms"
                       if "search" in file else
                       f"AssertionError: expected 1 email in outbox, got 0 (queue lag {rng.randint(120, 900)}ms)")
                exc, text = msg.split(": ", 1)
                f = ET.SubElement(tc, "failure", {"message": msg, "type": exc})
                f.text = _tb(file, line, exc, text)
                counts["failures"] += 1
            elif key == REGRESS[0] and index >= REGRESS[1]:
                msg = "AssertionError: expected total 1999.00 got 2099.00 (VAT 12% applied twice)"
                f = ET.SubElement(tc, "failure", {"message": msg, "type": "AssertionError"})
                f.text = _tb(file, line, "AssertionError", msg.split(": ", 1)[1])
                counts["failures"] += 1
            elif key == RECOVER[0] and index < RECOVER[1]:
                msg = f"FileNotFoundError: /tmp/thumbs/{rng.randint(1000, 9999)}/cover.webp"
                e = ET.SubElement(tc, "error", {"message": msg, "type": "FileNotFoundError"})
                e.text = _tb(file, line, "FileNotFoundError", msg.split(": ", 1)[1])
                counts["errors"] += 1
            elif last and file.endswith("test_orders.py") and short in DB_DOWN:
                msg = (f"OperationalError: could not connect to server at 10.0.{rng.randint(1, 9)}.{rng.randint(2, 250)}:5432 "
                       f"after {rng.randint(3, 5)} attempts")
                e = ET.SubElement(tc, "error", {"message": msg, "type": "psycopg.OperationalError"})
                e.text = _tb(file, line, "OperationalError", msg.split(": ", 1)[1])
                counts["errors"] += 1
                t = 5.0 + rng.uniform(0, 0.4)
            elif key == RERUN and index % 3 == 1:
                ET.SubElement(tc, "flakyFailure", {"message": "429 Too Many Requests", "type": "HTTPError"})
                t *= 2
            if key == "tests/test_checkout.py::payment_success":
                ET.SubElement(tc, "system-out").text = "payment gateway: sandbox\ncharge id ch_" + str(1000 + index)
            tc.set("time", f"{t:.3f}")
            total_time += t
    for k, v in counts.items():
        suite.set(k, str(v))
    suite.set("time", f"{total_time:.3f}")
    ET.indent(root)
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="utf-8")


def generate(out_dir: str, runs: int = 8, seed: int = 42) -> List[str]:
    """Пишет run-01.xml … run-NN.xml в out_dir и возвращает список путей."""
    if runs < 1:
        raise ValueError("runs должно быть ≥ 1")
    rng = random.Random(seed)
    os.makedirs(out_dir, exist_ok=True)
    start = _dt.datetime(2026, 12, 1, 9, 0, 0)
    paths = []
    width = max(2, len(str(runs)))
    for i in range(runs):
        data = make_run(i, runs, rng, start + _dt.timedelta(hours=6 * i))
        path = os.path.join(out_dir, f"run-{i + 1:0{width}d}.xml")
        with open(path, "wb") as fh:
            fh.write(data)
        paths.append(path)
    return paths
