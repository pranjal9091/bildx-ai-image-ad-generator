#!/usr/bin/env python3
"""Capture authentic UI screenshots of the live running BILDX AI application."""

import asyncio
import base64
import json
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

import websockets

SCREENSHOTS_DIR = Path("docs/screenshots")
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)

CHROME_BIN = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = 9222


async def send_cdp(ws, method: str, params: dict | None = None, req_id: int = 1) -> dict:
    msg = {"id": req_id, "method": method, "params": params or {}}
    await ws.send(json.dumps(msg))
    while True:
        resp = await ws.recv()
        data = json.loads(resp)
        if data.get("id") == req_id:
            return data


async def evaluate_js(ws, expr: str, req_id: int) -> dict:
    return await send_cdp(
        ws, "Runtime.evaluate", {"expression": expr, "returnByValue": True}, req_id
    )


async def capture_screenshot(ws, output_path: Path, req_id: int) -> None:
    res = await send_cdp(ws, "Page.captureScreenshot", {"format": "png"}, req_id)
    b64_data = res["result"]["data"]
    output_path.write_bytes(base64.b64decode(b64_data))
    print(f"Captured: {output_path} ({output_path.stat().st_size / 1024:.1f} KB)")


async def main():
    print("Launching headless Chrome for authentic screenshot capture...")
    cmd = [
        CHROME_BIN,
        "--headless=new",
        f"--remote-debugging-port={PORT}",
        "--window-size=1280,960",
        "--hide-scrollbars",
        "http://localhost:3000",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)

    try:
        # Get page websocket debugger URL
        targets_raw = urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json").read()
        targets = json.loads(targets_raw.decode("utf-8"))
        page_target = next(t for t in targets if t.get("type") == "page")
        ws_url = page_target["webSocketDebuggerUrl"]

        async with websockets.connect(ws_url) as ws:
            await send_cdp(ws, "Page.enable", {}, 1)
            await send_cdp(ws, "Runtime.enable", {}, 2)

            # Wait for React SPA to mount
            await asyncio.sleep(2)

            # 1. Screenshot of the Generation Form
            print("Capturing 01_generation_form.png...")
            await capture_screenshot(ws, SCREENSHOTS_DIR / "01_generation_form.png", 10)

            # 2. Click preset button: "AeroBottle Titanium"
            print("Populating preset 'AeroBottle Titanium'...")
            click_preset_js = """
            (() => {
                const btn = Array.from(document.querySelectorAll('button'))
                    .find(b => b.textContent.includes('AeroBottle Titanium'));
                if (btn) { btn.click(); return true; }
                return false;
            })()
            """
            await evaluate_js(ws, click_preset_js, 20)
            await asyncio.sleep(1.5)

            # 3. Click "Generate Advertisement" button
            print("Submitting ad generation job...")
            click_submit_js = """
            (() => {
                const btn = Array.from(document.querySelectorAll('button'))
                    .find(b => b.textContent.includes('Generate Advertisement'));
                if (btn) { btn.click(); return true; }
                return false;
            })()
            """
            await evaluate_js(ws, click_submit_js, 30)
            await asyncio.sleep(1.0)

            # 4. Screenshot of the Processing View
            print("Capturing 02_processing_workflow.png...")
            await capture_screenshot(ws, SCREENSHOTS_DIR / "02_processing_workflow.png", 40)

            # 5. Wait for generation to reach result view (poll in JS)
            print("Awaiting completion for Result View...")
            poll_js = (
                "document.body.innerText.includes('Finished Advertisement') || "
                "document.body.innerText.includes('Grounded Creative Deliverable')"
            )
            for _ in range(30):
                res = await evaluate_js(ws, poll_js, 50)
                if res.get("result", {}).get("result", {}).get("value") is True:
                    break
                await asyncio.sleep(0.5)

            await asyncio.sleep(1.0)

            # 6. Screenshot of the Result View
            print("Capturing 03_completed_result.png...")
            await capture_screenshot(ws, SCREENSHOTS_DIR / "03_completed_result.png", 60)

            # 7. Copy contact sheet
            contact_src = Path("backend/data/samples/contact_sheet.png")
            if contact_src.exists():
                shutil.copy(contact_src, SCREENSHOTS_DIR / "04_contact_sheet.png")
                print(f"Copied contact sheet to {SCREENSHOTS_DIR / '04_contact_sheet.png'}")

        print("Authentic screenshots successfully captured!")

    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    asyncio.run(main())
