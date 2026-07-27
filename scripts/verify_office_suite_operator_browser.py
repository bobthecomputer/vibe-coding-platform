"""Browser proof for real LibreOffice/Pandoc Office Suite operator workflows."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PROOF_DIR = ROOT / ".agent_control" / "capability_os" / "qa"
OUTPUT_DIR = ROOT / ".agent_control" / "capability_os" / "outputs"
PASSWORD_FILE = ROOT / ".agent_control" / "grand_agent_admin_password.txt"
BASE = os.environ.get("NEYVIA_OFFICE_PROOF_BASE", "http://127.0.0.1:47880").rstrip("/")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_login() -> tuple[str, str]:
    text = PASSWORD_FILE.read_text(encoding="utf-8")
    username = ""
    password = ""
    for line in text.splitlines():
        if not username:
            match = re.match(r"\s*Username:\s*(.+?)\s*$", line, flags=re.IGNORECASE)
            if match:
                username = match.group(1).strip()
        if not password:
            match = re.match(r"\s*Password:\s*(.+?)\s*$", line, flags=re.IGNORECASE)
            if match:
                password = match.group(1).strip()
    if not username:
        account = json.loads(
            (ROOT / ".agent_control" / "grand_agent_web_admin.json").read_text(
                encoding="utf-8"
            )
        )
        username = str(account.get("username") or "admin")
    if not username or not password:
        raise RuntimeError("Missing local Neyvia login credentials")
    return username, password


def _backend(context, command: str, payload: dict) -> dict:
    response = context.request.post(
        f"{BASE}/api/backend",
        data=json.dumps({"command": command, "payload": payload}),
        headers={"Content-Type": "application/json"},
    )
    if not response.ok:
        raise RuntimeError(
            f"{command} HTTP {response.status}: {response.text()[:400]}"
        )
    body = response.json()
    if not body.get("ok"):
        raise RuntimeError(f"{command} returned ok=false: {body}")
    return body.get("data") or {}


def _fill_common_and_run(page, *, path: str, output_format: str | None, output_path: str) -> str:
    if page.locator('[data-office-field="path"]').count():
        page.locator('[data-office-field="path"]').fill(path)
    if output_format and page.locator('[data-office-field="outputFormat"]').count():
        field = page.locator('[data-office-field="outputFormat"]')
        tag = field.evaluate("node => node.tagName")
        if str(tag).upper() == "SELECT":
            field.select_option(output_format)
        else:
            field.fill(output_format)
    if page.locator('[data-office-field="outputPath"]').count():
        page.locator('[data-office-field="outputPath"]').fill(output_path)
    page.locator('[data-office-approve="true"]').check()
    page.wait_for_timeout(250)
    execute = page.locator('[data-office-action="execute"]')
    if execute.is_disabled():
        raise RuntimeError("Execute stayed disabled after approve/fill")
    execute.click()
    page.locator('[data-office-proof="true"]').wait_for(state="visible", timeout=180000)
    page.wait_for_timeout(400)
    return page.locator('[data-office-proof="true"]').get_attribute("data-office-outcome") or ""


def main() -> int:
    PROOF_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    username, password = load_login()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    debug_shot = PROOF_DIR / f"grok-g2-office-browser-debug-{stamp}.png"
    panel_shot = PROOF_DIR / f"grok-g2-office-browser-panel-{stamp}.png"
    receipt_path = PROOF_DIR / f"grok-g2-office-browser-proof-{stamp}.json"

    source = OUTPUT_DIR / f"g2-office-source-{stamp}.md"
    source.write_text(
        "# G2 Office browser proof\n\n"
        "Real Pandoc convert and LibreOffice PDF render through the operator panel.\n",
        encoding="utf-8",
    )
    docx = OUTPUT_DIR / f"g2-office-pandoc-{stamp}.docx"
    pdf = OUTPUT_DIR / f"g2-office-libreoffice-{stamp}.pdf"
    for path in (docx, pdf):
        if path.exists():
            path.unlink()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 960})
        page = context.new_page()

        login = context.request.post(
            f"{BASE}/api/auth/login",
            data=json.dumps({"username": username, "password": password}),
            headers={"Content-Type": "application/json"},
        )
        if not login.ok:
            raise RuntimeError(f"Login failed HTTP {login.status}: {login.text()[:400]}")

        lo_data = _backend(
            context,
            "describe_tool_suite_command",
            {"toolId": "tool.libreoffice"},
        )
        pandoc_data = _backend(
            context,
            "describe_tool_suite_command",
            {"toolId": "tool.pandoc"},
        )

        page.goto(f"{BASE}/control", wait_until="domcontentloaded", timeout=120000)

        lab = page.locator('button:has-text("Lab")')
        office_button = page.locator('[data-neyvia-lab-action="office-suite"]')
        loading = page.locator("text=Loading live control shell")
        for attempt in range(90):
            page.wait_for_timeout(2000)
            print(
                f"wait {attempt}: lab={lab.count()} office={office_button.count()} "
                f"loading={loading.count()} buttons={page.locator('button').count()}"
            )
            if office_button.count() > 0:
                break
            if loading.count() == 0 and lab.count() > 0 and page.locator("button").count() > 8:
                break
            if attempt in {10, 20, 40}:
                page.screenshot(path=str(debug_shot), full_page=True)

        page.screenshot(path=str(debug_shot), full_page=True)

        if office_button.count() == 0 and lab.count() > 0:
            lab.first.click()
            page.wait_for_timeout(2000)

        if office_button.count() == 0:
            raise RuntimeError(
                "Office Suite Lab entry not found. "
                f"Debug screenshot: {debug_shot}"
            )

        office_button.first.click()
        panel = page.locator('[data-neyvia-office-suite="true"]')
        panel.wait_for(state="visible", timeout=30000)
        page.wait_for_timeout(1200)

        availability = page.locator('[data-office-availability="true"]')
        availability.wait_for(state="visible", timeout=10000)
        common_fields = page.locator('[data-office-fields="common"]')
        advanced_fields = page.locator('[data-office-fields="advanced"]')

        # 1) Real Pandoc convert through the operator UI.
        page.locator('[data-office-tool="tool.pandoc"]').click()
        page.wait_for_timeout(1500)
        page.locator('[data-office-field="operationId"]').select_option("document.convert")
        page.wait_for_timeout(800)
        convert_outcome = _fill_common_and_run(
            page,
            path=str(source),
            output_format="docx",
            output_path=str(docx),
        )
        convert_proof_text = page.locator('[data-office-proof="true"]').inner_text()

        # 2) Real LibreOffice PDF render of the editable DOCX.
        page.locator('[data-office-tool="tool.libreoffice"]').click()
        page.wait_for_timeout(1500)
        page.locator('[data-office-field="operationId"]').select_option("office.render-pdf")
        page.wait_for_timeout(800)
        render_outcome = _fill_common_and_run(
            page,
            path=str(docx),
            output_format=None,
            output_path=str(pdf),
        )
        render_proof_text = page.locator('[data-office-proof="true"]').inner_text()

        page.screenshot(path=str(panel_shot), full_page=True)

        live_convert_proven = convert_outcome == "verified" and docx.is_file()
        live_render_proven = render_outcome == "verified" and pdf.is_file()
        gate_passed = live_convert_proven and live_render_proven and source.is_file()

        proof = {
            "schema": "neyvia.office_suite.browser_proof.v1",
            "stamp": stamp,
            "panelVisible": panel.count() > 0,
            "availabilityVisible": availability.count() > 0,
            "commonFieldsVisible": common_fields.count() > 0,
            "advancedFieldsPresent": advanced_fields.count() > 0,
            "describe": {
                "libreoffice": {
                    "agentReady": lo_data.get("agentReady") is True,
                    "state": lo_data.get("state"),
                    "operationCount": len(lo_data.get("operations") or []),
                    "selectedVersion": lo_data.get("selectedVersion"),
                },
                "pandoc": {
                    "agentReady": pandoc_data.get("agentReady") is True,
                    "state": pandoc_data.get("state"),
                    "operationCount": len(pandoc_data.get("operations") or []),
                    "selectedVersion": pandoc_data.get("selectedVersion"),
                },
            },
            "pandocConvert": {
                "outcome": convert_outcome,
                "outputExists": docx.is_file(),
                "outputSha256": sha256_file(docx) if docx.is_file() else "",
                "outputBytes": docx.stat().st_size if docx.is_file() else 0,
                "sourceExists": source.is_file(),
                "proofContainsHash": "sha256" in convert_proof_text.lower(),
                "proofContainsVerification": "verification" in convert_proof_text.lower()
                or "passed" in convert_proof_text.lower(),
            },
            "libreofficeRender": {
                "outcome": render_outcome,
                "outputExists": pdf.is_file(),
                "outputSha256": sha256_file(pdf) if pdf.is_file() else "",
                "outputBytes": pdf.stat().st_size if pdf.is_file() else 0,
                "editableSourceExists": docx.is_file(),
                "proofContainsHash": "sha256" in render_proof_text.lower(),
                "proofContainsVerification": "verification" in render_proof_text.lower()
                or "passed" in render_proof_text.lower(),
            },
            "liveConvertProven": live_convert_proven,
            "liveRenderProven": live_render_proven,
            "gatePassed": gate_passed,
            "screenshots": {
                "debug": str(debug_shot.relative_to(ROOT)).replace("\\", "/"),
                "panel": str(panel_shot.relative_to(ROOT)).replace("\\", "/"),
            },
            "hashes": {
                "debugScreenshotSha256": sha256_file(debug_shot),
                "panelScreenshotSha256": sha256_file(panel_shot),
                "sourceSha256": sha256_file(source),
            },
        }
        receipt_path.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(proof, indent=2))
        print(f"PROOF_JSON={receipt_path}")
        print(f"PROOF_JSON_SHA256={sha256_file(receipt_path)}")
        browser.close()

    if not gate_passed:
        raise SystemExit(
            "G2 Office browser exit gate FAILED: "
            f"convert={convert_outcome} render={render_outcome} "
            f"docx={docx.exists()} pdf={pdf.exists()}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
