"""Optional real Chromium smoke: signup, prediction, chat, question, mobile, offline.

Install: pip install playwright && python -m playwright install chromium
Run: python scripts/checks/check_ui.py
"""
import os
import subprocess
import sys
import tempfile
import time
import socket
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright,expect

root=Path(__file__).resolve().parents[2]
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
base=f"http://127.0.0.1:{port}"
with tempfile.TemporaryDirectory() as tmp:
    env={**os.environ,"DATA_DIR":tmp,"SIMULATOR_ENABLED":"false","AI_API_KEY":"","REDIS_URL":"",
         "ADMIN_EMAIL":"operator@example.com","ADMIN_PASSWORD":"test-admin-password","JWT_SECRET":"ui-test-secret-not-for-production-123"}
    server=subprocess.Popen([sys.executable,"-m","uvicorn","backend.krikbuzz.main:app","--host","127.0.0.1","--port",str(port)],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=base,trust_env=False) as api:
            for _ in range(100):
                try:
                    if api.get("/api/health").status_code==200:break
                except httpx.HTTPError:pass
                time.sleep(.05)
            admin=api.post("/api/auth/login",json={"email":"operator@example.com","password":"test-admin-password"}).json()["token"]
            headers={"Authorization":"Bearer "+admin}
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM_PATH") or None)
                context=browser.new_context(viewport={"width":390,"height":844})
                page=context.new_page();errors=[]
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto(base)
                expect(page.locator("#connection")).to_contain_text("Live")
                page.locator("#account-btn").click()
                page.locator("#auth-toggle").click()
                page.locator("#auth-name").fill("UI Test")
                page.locator("#auth-email").fill("ui@example.com")
                page.locator("#auth-password").fill("long-ui-password")
                page.locator("#auth-submit").click()
                expect(page.locator("#account-btn")).to_have_text("Sign out")
                page.locator('[data-bucket="6-10"]').click()
                page.locator("#predict-btn").click()
                expect(page.locator("#predict-btn")).to_have_text("Prediction locked")
                api.post("/api/matches/demo/simulate?result=4",headers=headers)
                expect(page.locator("#score")).to_have_text("4/0")
                page.locator("#chat-input").fill("Great cricket!")
                page.locator("#chat-form button").click()
                expect(page.locator("#chat")).to_contain_text("Great cricket!")
                page.locator('[data-question="Who is the top scorer?"]').click()
                expect(page.locator("#answer")).to_contain_text("4 runs")
                page.locator("#scorecard-tab").focus()
                page.keyboard.press("ArrowRight")
                expect(page.locator("#summary-tab")).to_have_attribute("aria-selected","true")
                # Check actual rendered widths at mobile and desktop.
                for width,height in [(390,844),(1440,1000)]:
                    page.set_viewport_size({"width":width,"height":height})
                    assert page.evaluate("document.documentElement.scrollWidth")<=width
                page.evaluate("navigator.serviceWorker.ready")
                page.wait_for_function("navigator.serviceWorker.controller !== null")
                context.set_offline(True)
                page.reload()
                expect(page.locator("#score")).to_have_text("4/0")
                context.set_offline(False)
                api.post("/api/matches/demo/simulate?result=1",headers=headers)
                expect(page.locator("#score")).to_have_text("5/0",timeout=15000)
                assert not errors,errors
                browser.close()
        print("PASS: browser signup, prediction, live score, chat, ask, keyboard tabs, responsive widths, offline score and reconnect")
    finally:
        server.terminate()
        try:server.wait(timeout=5)
        except subprocess.TimeoutExpired:server.kill();server.wait()
