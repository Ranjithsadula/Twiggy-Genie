import os
from playwright.sync_api import sync_playwright, expect

with sync_playwright() as pw:
    b = pw.chromium.launch(
        headless=True, executable_path=os.getenv("CHROME_BIN") or None
    )
    p = b.new_page()
    p.on("pageerror", lambda e: print("ERROR", e))
    p.set_default_timeout(6500)
    p.goto(os.getenv("BASE_URL", "http://127.0.0.1:8000"))
    click = lambda t: p.get_by_text(t, exact=True).first.click()
    click("Try a guest session")
    click("Profile")
    p.locator("select").nth(1).select_option("nonveg")
    p.get_by_label("Default limit", exact=False).fill("5000")
    click("Approve and save")
    p.get_by_text("Full menu", exact=False).first.click()
    assert all("nonveg" in s for s in p.locator("section article").all_inner_texts())
    print("nonveg menu", p.locator("section article").first.inner_text())
    p.get_by_text("Add ₹", exact=False).first.click()
    qty = p.get_by_test_id("qty")
    expect(qty).to_have_text("1")
    p.get_by_label("Increase").dblclick(delay=1)
    expect(qty).to_have_text("3")
    click("2×")
    expect(qty).to_have_text("2")
    click("3×")
    expect(qty).to_have_text("3")
    p.get_by_label("Decrease").click()
    expect(qty).to_have_text("2")
    print("rapid cart ok")
    p.reload()
    expect(qty).to_have_text("2")
    click("Profile")
    assert p.locator("select").nth(1).input_value() == "nonveg"
    click("Genie")
    for msg, q in [("triple it", "3"), ("double", "2")]:
        p.get_by_label("Message", exact=True).fill(msg)
        click("Send")
        expect(qty).to_have_text(q)
        p.wait_for_timeout(450)
    print("chat ok")
    click("Review order →")
    p.get_by_text("Confirm ₹", exact=False).first.click()
    delivery = p.locator("aside .delivery b")
    for s in ["PLACED", "ACCEPTED", "PREPARING", "OUT FOR DELIVERY", "DELIVERED"]:
        expect(delivery).to_have_text(s, timeout=38000)
        print("delivery", s)
