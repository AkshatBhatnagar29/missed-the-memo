"""Plays one round through the real interface with four phone-sized browsers.

    pip install playwright && playwright install chromium
    python scripts/browser_check.py http://localhost:8000
"""

import sys

from playwright.sync_api import sync_playwright

base = sys.argv[1].rstrip("/")
names = ["Ana", "Ben", "Cara", "Dan"]

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=sys.argv[2] if len(sys.argv) > 2 else None)
    errors: list[str] = []
    pages = []
    for _ in names:
        page = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True).new_page()
        page.set_default_timeout(15_000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        pages.append(page)

    host = pages[0]
    host.goto(base)
    host.click("text=Start a room")
    host.fill("input", names[0])
    host.click("text=Create room")
    code = host.inner_text(".code")
    for page, name in zip(pages[1:], names[1:]):
        page.goto(f"{base}/{code}")
        page.fill("input", name)
        page.click("text=Join room")
        page.wait_for_selector("text=Waiting for Ana")
    for _ in range(2):
        host.click("[aria-label='Fewer Rounds']")
    host.click("text=Start game")

    impostor = None
    for page, name in zip(pages, names):
        memo = page.locator(".memo-button")
        memo.dispatch_event("pointerdown")
        if "missed" in page.inner_text(".memo-word"):
            impostor = name
        memo.dispatch_event("pointerup")
        page.click("text=Got it")
    assert impostor, "somebody must be the impostor"

    for n in range(8):
        host.wait_for_function(f"document.querySelectorAll('.clues q').length === {n}")
        while not (turn := next((p for p in pages if p.locator("#clue").count()), None)):
            host.wait_for_timeout(50)
        turn.fill("#clue", f"clue number {n}")
        turn.click("text=Send")

    pages[2].reload()  # A refresh mid-game must land back in the same seat.
    for page in pages:
        page.click("text=Ready to vote")
    for page, name in zip(pages, names):
        page.wait_for_selector("text=Cast your vote")
        page.locator("button.person", has_text=impostor if name != impostor else "").first.click()
    pages[names.index(impostor)].locator(".options button").first.click()
    for page in pages:
        page.click("text=See the results")
    host.wait_for_selector(".standings")
    host.click("text=Play again")
    host.wait_for_selector(".code")
    assert not errors, errors
    print("browser check passed")
