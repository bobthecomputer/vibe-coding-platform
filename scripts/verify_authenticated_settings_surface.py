#!/usr/bin/env python3
"""Verify the authenticated Settings runtime journey in a real browser.

The check deliberately stops at the install confirmation. It proves that the
optional-runtime catalogue is visible and usable without changing the machine.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright


VIEWPORTS = (
    {"name": "desktop", "width": 1440, "height": 1000},
    {"name": "phone", "width": 390, "height": 844},
)


def _clipped(value: object, limit: int = 1_000) -> str:
    return " ".join(str(value or "").split())[:limit]


def _write_receipt(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _open_local_session(page: Page, base_url: str, timeout_ms: int) -> None:
    page.goto(f"{base_url}/control", wait_until="domcontentloaded", timeout=timeout_ms)
    page.wait_for_load_state("networkidle", timeout=timeout_ms)
    status = page.evaluate(
        """
        async () => {
          const response = await fetch('/api/auth/local-session', { method: 'POST' });
          return response.status;
        }
        """
    )
    if status != 200:
        raise RuntimeError(f"local session bootstrap returned HTTP {status}")
    page.goto(
        f"{base_url}/control?surface=settings&settingsTab=runtimes&tour=0",
        wait_until="domcontentloaded",
        timeout=timeout_ms,
    )


def _verify_runtime_panel(page: Page, *, open_confirmation: bool, timeout_ms: int) -> dict[str, Any]:
    page.locator(".fluxos-shell").wait_for(state="visible", timeout=timeout_ms)
    panel = page.locator('[data-settings-runtimes-panel="true"]')
    panel.wait_for(state="visible", timeout=timeout_ms)

    manager = panel.locator('[aria-label="Optional command-line runtimes"]')
    manager.wait_for(state="visible", timeout=timeout_ms)
    copy = _clipped(manager.inner_text(), 8_000)
    required_copy = (
        "Install only what your work needs",
        "never changes the system PATH",
    )
    missing_copy = [fragment for fragment in required_copy if fragment not in copy]
    if missing_copy:
        raise RuntimeError(f"runtime manager is missing trust copy: {missing_copy}")

    rows = manager.locator("[data-cli-runtime]")
    rows.first.wait_for(state="visible", timeout=timeout_ms)
    row_count = rows.count()
    if row_count < 3:
        raise RuntimeError(f"runtime manager returned only {row_count} catalogue rows")

    action_count = manager.locator("[data-cli-action]").count()
    confirmation_checked = False
    if open_confirmation:
        install_button = manager.locator('[data-cli-action="install"]:visible').first
        if install_button.count():
            install_button.click(timeout=timeout_ms)
            confirmation = page.locator('[data-cli-installer-confirmation="true"]')
            confirmation.wait_for(state="visible", timeout=timeout_ms)
            confirmation_copy = _clipped(confirmation.inner_text(), 4_000)
            for fragment in ("SHA-512", "Installed size", "Version"):
                if fragment not in confirmation_copy:
                    raise RuntimeError(
                        f"CLI confirmation is missing required detail: {fragment}"
                    )
            page.get_by_role("button", name="Cancel", exact=True).click(timeout=timeout_ms)
            confirmation.wait_for(state="detached", timeout=timeout_ms)
            confirmation_checked = True

    body_width = page.evaluate("document.documentElement.scrollWidth")
    viewport_width = page.evaluate("window.innerWidth")
    if body_width > viewport_width + 2:
        raise RuntimeError(
            f"settings surface overflows horizontally ({body_width}px > {viewport_width}px)"
        )

    return {
        "runtimeRows": row_count,
        "runtimeActions": action_count,
        "confirmationChecked": confirmation_checked,
        "horizontalOverflow": False,
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    base_url = str(args.base_url).rstrip("/")
    output_dir = Path(args.out_dir).resolve()
    timeout_ms = max(10_000, int(args.timeout_seconds) * 1_000)
    output_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            args=[
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-default-apps",
                "--disable-gpu",
                "--no-first-run",
            ],
        )
        try:
            for viewport in VIEWPORTS:
                console_errors: list[str] = []
                page_errors: list[str] = []
                failed_requests: list[dict[str, str]] = []
                context = browser.new_context(
                    viewport={
                        "width": viewport["width"],
                        "height": viewport["height"],
                    },
                    service_workers="block",
                )
                try:
                    page = context.new_page()
                    page.set_default_timeout(timeout_ms)
                    page.set_default_navigation_timeout(timeout_ms)
                    page.on(
                        "console",
                        lambda message: console_errors.append(_clipped(message.text))
                        if message.type == "error"
                        else None,
                    )
                    page.on("pageerror", lambda error: page_errors.append(_clipped(error)))
                    page.on(
                        "requestfailed",
                        lambda request: failed_requests.append(
                            {
                                "method": request.method,
                                "url": request.url,
                                "error": _clipped(request.failure),
                            }
                        ),
                    )

                    _open_local_session(page, base_url, timeout_ms)
                    proof = _verify_runtime_panel(
                        page,
                        open_confirmation=viewport["name"] == "desktop",
                        timeout_ms=timeout_ms,
                    )
                    screenshot = output_dir / f"settings-runtimes-{viewport['name']}.png"
                    page.screenshot(path=str(screenshot), full_page=True)
                    if page_errors:
                        raise RuntimeError(f"page errors: {page_errors}")
                    if console_errors:
                        raise RuntimeError(f"console errors: {console_errors}")
                    expected_navigation_aborts = [
                        request
                        for request in failed_requests
                        if request["url"].endswith("/api/auth/local-session")
                        and request["error"] == "net::ERR_ABORTED"
                    ]
                    unexpected_failed_requests = [
                        request
                        for request in failed_requests
                        if request not in expected_navigation_aborts
                    ]
                    if unexpected_failed_requests:
                        raise RuntimeError(
                            f"unexpected failed requests: {unexpected_failed_requests}"
                        )
                    results.append(
                        {
                            **viewport,
                            "status": "passed",
                            "screenshot": str(screenshot),
                            "consoleErrors": console_errors,
                            "failedRequests": unexpected_failed_requests,
                            "expectedNavigationAborts": len(expected_navigation_aborts),
                            **proof,
                        }
                    )
                finally:
                    context.close()
        finally:
            browser.close()

    return {
        "schema": "neyvia.authenticated_settings_verification/1",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "baseUrl": base_url,
        "status": "passed",
        "mutationsPerformed": False,
        "viewports": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify authenticated runtime settings without installing anything."
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:1420")
    parser.add_argument("--out-dir", default="tmp-ui-checks/authenticated-settings")
    parser.add_argument("--timeout-seconds", type=int, default=30)
    args = parser.parse_args()
    receipt_path = Path(args.out_dir).resolve() / "receipt.json"
    try:
        receipt = run(args)
    except Exception as exc:
        receipt = {
            "schema": "neyvia.authenticated_settings_verification/1",
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "baseUrl": str(args.base_url),
            "status": "failed",
            "mutationsPerformed": False,
            "error": _clipped(exc, 4_000),
        }
        _write_receipt(receipt_path, receipt)
        print(json.dumps(receipt, indent=2))
        return 2
    _write_receipt(receipt_path, receipt)
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
