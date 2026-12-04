"""Check the dashboard's normal, stale, missing-study and error states."""

import argparse
import base64
import json
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os
import shutil
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright
from yfinance.pricing_pb2 import PricingData

ROOT = Path(__file__).resolve().parents[1]


def fixture_report():
    now = datetime.now(timezone.utc)
    date = (now - timedelta(days=1)).date().isoformat()
    metric = dict(sharpe=0.5, cagr_pct=2.8, max_dd_pct=-4.0, n_days=344)
    positions = [
        dict(market=k, status="READY", fresh=True, side="LONG", next_open_exposure=.1,
             last_close=100.25, as_of=date)
        for k in ["MNQ", "ES", "XAUUSD", "EURUSD", "USDJPY", "JPXJPY", "WTIUSD"]
    ]
    positions[-1].update(status="STALE", fresh=False, side="SHORT", as_of="2016-01-01")
    return {
        "schema_version": 2, "operational": "DEGRADED", "data_as_of": date,
        "generated_utc": now.isoformat(), "positions": positions, "verdict": "Fixture baseline.",
        "checks": [], "metrics": {k:metric for k in ("development", "reused_evaluation", "full")},
        "curve": [{"date":"2014-01-01","equity":1}, {"date":date,"equity":1.13}],
        "activity":{"closed_cycles":57, "fills_per_year":98., "cycles_per_year":20., "median_hold_calendar_days":16.},
        "limitations": [], "fills": [], "input_and_engine_sha256": "demo"
    }


def fixture_experiment():
    old = dict(sharpe=0.8, calmar=.45, sortino=1.1, cagr_pct=4., total_return_pct=8.,
               max_dd_pct=-8., closed_cycle_profit_factor=1.24, days=435)
    recent = {**old, "days":9, "total_return_pct":.8}
    return {"as_of":"2020-05-01", "selected":"weekly", "promoted":False,
            "windows":{"reserved":{"start":"2020-04-20","end":"2020-05-01"}},
            "comparisons":{"validation":{"selector":old,"selected":old,"baseline":old,"benchmark":old},
                           "reserved":{"selected":recent,"baseline":recent,"benchmark":recent}}}


def check_fixtures(browser, url):
    page = browser.new_page(viewport={"width":1100,"height":780})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    report = fixture_report()
    page.route("**/data.json", lambda r:r.fulfill(json=report))
    page.route("**/experiment.json", lambda r:r.fulfill(json=fixture_experiment()))
    page.goto(url)
    page.locator("#study-details").wait_for(state="visible")
    assert page.locator("#positions tr").first.locator("td").nth(1).text_content() == "LONG"
    assert page.locator("#positions tr").last.locator("td").nth(1).text_content() == "—"
    assert page.locator("#positions tr").last.locator("td").nth(2).text_content() == "—"
    assert page.locator("#activity strong").first.text_content() == "16.0 days"
    assert page.locator("#study-window").input_value() == "reserved"
    assert page.locator("#comparison tr").count() == 3
    assert page.locator("#comparison tr").first.locator("td").nth(4).text_content() == "—"
    page.select_option("#study-window", "validation")
    assert page.locator("#comparison tr").count() == 4
    assert "Walk-forward selector" in page.locator("#comparison").text_content()

    report["generated_utc"] = "2013-01-01T06:00:00Z"
    page.reload()
    page.wait_for_function("document.getElementById('status').textContent === 'STALE REPORT'")
    for row in page.locator("#positions tr").all():
        assert row.locator("td").nth(1).text_content() == "—"
        assert row.locator("td").nth(2).text_content() == "—"

    page.unroute("**/experiment.json")
    page.route("**/experiment.json", lambda r:r.fulfill(status=404,body="Missing"))
    page.reload()
    page.wait_for_function("document.getElementById('study-summary').textContent.includes('unavailable')")
    assert page.locator("#app").is_visible()
    assert page.locator("#study-details").is_hidden()

    page.unroute("**/data.json")
    page.route("**/data.json", lambda r:r.fulfill(status=500,body="Missing"))
    page.reload()
    page.wait_for_function("document.getElementById('status').textContent === 'REPORT UNAVAILABLE'")
    assert page.locator("#loading").is_visible()
    assert not errors, errors
    page.close()



def check_intraday(browser, url):
    page = browser.new_page(viewport={"width":390, "height":844})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    now = datetime(2026, 12, 3, 13, tzinfo=timezone.utc)
    page.clock.install(time=now)
    order = {"eligible_date":"2026-12-03", "recorded_utc":"2026-12-02T11:35:00Z",
             "targets":{"EURUSD":.10,"USDJPY":.05,"ES":.05}, "halted":False}
    upcoming = {**order, "eligible_date":"2026-12-04", "recorded_utc":"2026-12-03T11:00:00Z", "targets":{"EURUSD":-.10}}
    page.route("**/paper.json", lambda route: route.fulfill(
        json={"latest_order":upcoming, "recent_orders":[order, upcoming],
              "reference_closes":{"XAUUSD":{"symbol":"GC=F", "close":3700.12, "as_of":"2026-12-02"}}}))
    page.route("**/forward-orders.json", lambda route: route.fulfill(json={
        "names": {"one": "First contender", "two": "Second contender"},
        "policies": {"one": [{**order, "targets": {"EURUSD": .15}}],
                     "two": [{**order, "targets": {"EURUSD": -.05}}]},
    }))
    streams = []
    page.route_web_socket("wss://streamer.finance.yahoo.com/**", lambda stream: streams.append(stream))
    page.goto(url + "/live.html")
    page.get_by_text("is eligible. See the paper status", exact=False).wait_for()
    page.get_by_text("3 FX paper accounts available.", exact=True).wait_for()
    assert len(streams) == 1

    def quote(symbol, price, age_ms=0):
        time = page.evaluate("Date.now()") - age_ms
        data = PricingData(id=symbol, price=price, time=time, market_hours=1)
        streams[0].send(json.dumps({"message":base64.b64encode(data.SerializeToString()).decode()}))
        page.clock.run_for(350)

    quote("EURUSD=X", 1.10)
    assert "1.10000" in page.locator("#stream-quotes").inner_text()
    assert "Paused · press Start" in page.get_by_role("row", name="EURUSD EURUSD=X", exact=False).inner_text()
    gold = page.get_by_role("row", name="XAUUSD GC=F", exact=False).inner_text()
    assert "3700.12" in gold and "Last close · no streaming ticks" in gold
    assert page.locator("#stream-fill-count").inner_text() == "0"
    page.get_by_role("button", name="Start paper fills").click()
    quote("ES=F", 5500.)
    assert "Reference only" in page.get_by_role("row", name="ES ES=F", exact=False).inner_text()
    quote("JPY=X", 150., 32_000)
    assert "Stale or delayed" in page.locator("#stream-quotes").inner_text()
    assert page.locator("#stream-fill-count").inner_text() == "0"
    quote("EURUSD=X", 1.10)
    page.wait_for_function("document.getElementById('stream-fill-count').textContent === '1'", timeout=5000)
    assert "Open" in page.locator("#stream-fills").inner_text()
    quote("EURUSD=X", 1.11)
    assert page.locator("#stream-fill-count").inner_text() == "1"
    expect(page.locator("#stream-pnl")).to_have_text("$89.27")
    assert "Target applied" in page.get_by_role("row", name="EURUSD EURUSD=X", exact=False).inner_text()
    page.select_option("#stream-policy", "one")
    page.clock.run_for(350)
    expect(page.locator("#stream-positions")).to_contain_text("Long")
    expect(page.locator("#stream-pnl")).to_have_text("$133.91")
    page.select_option("#stream-policy", "two")
    page.clock.run_for(350)
    expect(page.locator("#stream-positions")).to_contain_text("Short")
    expect(page.locator("#stream-pnl")).to_have_text("-$46.27")
    page.select_option("#stream-policy", "baseline")
    page.clock.run_for(350)
    quote("JPY=X", 150.)
    page.wait_for_function("document.getElementById('stream-fill-count').textContent === '2'", timeout=5000)
    page.reload()
    page.get_by_role("button", name="Pause paper fills").wait_for()
    assert page.locator("#stream-fill-count").inner_text() == "2"
    page.get_by_text("3 FX paper accounts available.", exact=True).wait_for()
    page.select_option("#stream-policy", "one")
    page.wait_for_function("document.getElementById('stream-fill-count').textContent === '1'")
    page.get_by_role("button", name="Pause paper fills").click()
    page.reload()
    page.get_by_role("button", name="Start paper fills").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors, errors
    page.close()


def check_team_study(browser, url):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.goto(url + "/team-ml.html")
    page.locator("#team-result").wait_for(state="visible")
    assert page.locator("#team-rows tr").count() == 15
    assert "Diversified price guard" in page.locator("#team-summary").inner_text()
    page.select_option("#team-window", "recent")
    assert "17 sessions" in page.locator("#team-window-note").inner_text()
    assert page.locator("#team-rows tr").first.locator("td").nth(5).inner_text() == "—"
    page.locator("#team-stress").check()
    assert "twice the modeled costs" in page.locator("#team-window-note").inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.close()


def check_forward_lineup(browser, url, expected_accounts):
    page = browser.new_page(viewport={"width": 390, "height": 844})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url + "/forward.html#paper-accounts")
    page.locator("#paper").wait_for(state="visible")
    expect(page.locator("#paper-summary tbody tr")).to_have_count(expected_accounts)
    page.select_option("#paper-policy", "team_agreement")
    expect(page.locator("#order")).to_contain_text("Trader, investor and ML agreement")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors, errors
    page.close()


def main(fixtures_only=False):
    # Fixture-only mode cannot read any market results. The test server receives
    # only the three frontend source files, and Playwright supplies synthetic JSON.
    with tempfile.TemporaryDirectory() as tmp:
        directory = ROOT / "docs"
        if fixtures_only:
            for name in ("index.html", "dashboard.css", "dashboard.js"):
                shutil.copyfile(directory / name, Path(tmp) / name)
            directory = Path(tmp)
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=directory))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                executable = os.environ.get("CHROMIUM_BIN") or shutil.which("chromium")
                browser = p.chromium.launch(headless=True, executable_path=executable)
                url = f"http://127.0.0.1:{server.server_port}"
                check_fixtures(browser, url)
                if not fixtures_only:
                    check_intraday(browser, url)
                    if (directory / "team-ml.json").exists():
                        check_team_study(browser, url)
                    if (directory / "forward-orders.json").exists():
                        lineup = json.loads((directory / "forward-orders.json").read_text())["policies"]
                        check_forward_lineup(browser, url, len(lineup))
                if not fixtures_only:
                    page = browser.new_page(viewport={"width":1440,"height":1100})
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.goto(url)
                    page.locator("#app").wait_for(state="visible")
                    assert page.title() == "Quant Lab 2 · Research audit"
                    assert page.locator("#positions tr").count() == 7
                    assert page.locator("#metrics tr").count() == 3
                    assert page.locator("#chart path").count() == 1
                    if (directory / "experiment.json").exists():
                        page.locator("#study-details").wait_for(state="visible")
                        assert page.locator("#comparison tr").count() >= 2
                    out = ROOT / "artifacts"
                    out.mkdir(exist_ok=True)
                    page.screenshot(path=out / "dashboard-desktop.png", full_page=True)
                    page.set_viewport_size({"width":390,"height":844})
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                    page.screenshot(path=out / "dashboard-mobile.png", full_page=True)
                    if (directory / "paper.json").exists():
                        page.goto(url + "/paper.html")
                        page.locator("#paper-app").wait_for(state="visible")
                        assert page.locator("#paper-metrics strong").count() >= 12
                        assert page.locator("#paper-targets tr").count() == 6
                        assert page.locator("#oil-quote").text_content()
                        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                    assert not errors, errors
                browser.close()
                print("PASS: dashboard rendering, stale suppression, comparison windows and HTTP error states")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures-only", action="store_true")
    main(parser.parse_args().fixtures_only)
