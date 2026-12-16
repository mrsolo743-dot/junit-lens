"""Проверка HTML-отчёта в настоящем браузере (Playwright). Пропускается без playwright."""

import pytest

from junit_lens.demo import generate
from junit_lens.html_report import render_html
from junit_lens.parser import load_runs

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def page_url(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    generate(str(d), runs=8, seed=42)
    html = d / "report.html"
    html.write_text(render_html(load_runs([str(d)])), encoding="utf-8")
    return html.as_uri()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:  # браузер не установлен
            pytest.skip(f"Chromium недоступен: {exc}")
        yield b
        b.close()


def test_report_interactions(browser, page_url):
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(page_url)

    tabs = page.locator("#tabs button").all_inner_texts()
    assert tabs[0] == "Падения (5)" and "Нестабильные (3)" in tabs
    assert page.locator("#tabs button").first.get_attribute("aria-selected") == "true"
    assert page.locator(".cluster").count() == 2
    assert page.locator("#trend svg rect").count() > 8

    page.click("#tabs button:nth-child(2)")
    assert page.inner_text("#count") == "Показано 51 из 51"
    page.select_option("#status", "bad")
    assert page.inner_text("#count") == "Показано 5 из 5"
    page.select_option("#status", "")
    page.fill("#q", "search")
    assert page.inner_text("#count") == "Показано 7 из 7"
    page.fill("#q", "")
    page.select_option("#suite", "tests.test_orders")
    assert page.inner_text("#count") == "Показано 6 из 6"
    page.click("th[data-sort=time]")
    first = page.locator("#testsTable tbody tr.row").first.inner_text()
    assert "test_order_details" in first  # самый медленный сверху
    page.locator("#testsTable tbody tr.row").first.click()
    assert page.locator("tr.detail pre").count() >= 1

    page.click("#tabs button:nth-child(3)")
    assert page.locator('[data-tab="flaky"] .tl').count() >= 3

    page.click("#theme")
    assert page.evaluate("document.documentElement.dataset.theme") in ("dark", "light")

    page.set_viewport_size({"width": 390, "height": 800})
    assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    assert errors == []
    page.close()


def test_hash_opens_tab(browser, page_url):
    page = browser.new_page()
    page.goto(page_url + "#slow")
    assert page.locator('[data-tab="slow"]').is_visible()
    assert not page.locator('[data-tab="failures"]').is_visible()
    page.close()
