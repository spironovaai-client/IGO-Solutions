"""Browser tests (Playwright). Run: pytest -m e2e"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

WIDTHS = [375, 768, 1024, 1440]
PAGES = ["/", "/about", "/services/testing", "/products/i-know", "/products/rtls", "/contact",
         "/careers", "/news", "/resources/corporate-brochure", "/leadership", "/leadership/jay-pandya"]


def collect_errors(page: Page) -> list[str]:
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    return errors


def test_homepage_hero_animates_in(page: Page, base_url):
    errors = collect_errors(page)
    page.goto(base_url + "/")
    title = page.locator("#hero-title")
    expect(title).to_be_visible()
    # After the GSAP intro the words sit at their natural position (no leftover offset).
    page.wait_for_timeout(2200)
    box = page.locator("#hero-title .w__i").first.bounding_box()
    parent = page.locator("#hero-title .w").first.bounding_box()
    assert abs(box["y"] - parent["y"]) < 2
    expect(page.locator(".hero-scene")).to_be_visible()
    assert errors == []


def test_desktop_dropdown_keyboard(page: Page, base_url):
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base_url + "/")
    toggle = page.get_by_role("button", name="Products")
    toggle.focus()
    page.keyboard.press("Enter")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    menu = page.locator(".mega--products")
    expect(menu).to_be_visible()
    expect(menu.get_by_role("link", name="AICON")).to_be_visible()
    page.keyboard.press("Escape")
    expect(toggle).to_have_attribute("aria-expanded", "false")


def test_dropdown_click_navigates(page: Page, base_url):
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base_url + "/")
    page.get_by_role("button", name="Services").click()
    page.locator(".mega--services").get_by_role("link", name="Testing").click()
    expect(page).to_have_url(base_url + "/services/testing")
    expect(page.locator("h1")).to_have_text("Testing")


def test_mobile_menu(page: Page, base_url):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(base_url + "/")
    page.get_by_role("button", name="Open menu").click()
    menu = page.locator("#site-menu")
    expect(menu).to_be_visible()
    expect(menu.get_by_role("link", name="Careers")).to_be_visible()
    menu.get_by_role("button", name="Products").click()
    expect(menu.get_by_role("link", name="i-CATS")).to_be_visible()
    menu.get_by_role("button", name="Close menu").click()
    expect(menu).to_be_hidden()


MENU_GEOMETRY = """(name) => {
  const m = document.getElementById('site-menu');
  const r = m.getBoundingClientRect();
  const link = [...m.querySelectorAll('.mega__item')].find(a => a.offsetParent && a.textContent.includes(name));
  link.scrollIntoView({ block: 'center' });
  const b = link.getBoundingClientRect();
  const hit = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2);
  return { height: r.height, width: r.width, vw: innerWidth, vh: innerHeight, tappable: !!hit && link.contains(hit) };
}"""


@pytest.mark.parametrize("scrolled", [False, True], ids=["at-top", "scrolled-down"])
@pytest.mark.parametrize("menu,item", [("Services", "Testing"), ("Products", "AICON")])
def test_mobile_menu_dropdowns_fill_screen(page: Page, base_url, scrolled, menu, item):
    """Regression: the off-canvas menu collapsed to the header's height when the header
    had backdrop-filter (after scrolling, or when a dropdown opened), leaving it blank."""
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(base_url + "/")
    if scrolled:
        page.mouse.wheel(0, 3000)
        page.wait_for_timeout(1000)
    page.get_by_role("button", name="Open menu").click()
    menu_panel = page.locator("#site-menu")
    expect(menu_panel).to_be_visible()
    menu_panel.get_by_role("button", name=menu).click()
    expect(menu_panel.get_by_role("link", name=item)).to_be_visible()
    geo = page.evaluate(MENU_GEOMETRY, item)
    assert geo["height"] == geo["vh"], f"menu panel is {geo['height']}px tall, expected full height"
    assert geo["width"] == geo["vw"]
    assert geo["tappable"], f"{item} link is covered by another element"
    menu_panel.get_by_role("link", name=item).click()
    expect(page.locator("h1")).to_contain_text(item)


def test_product_showcase_tabs(page: Page, base_url):
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base_url + "/#products")
    tab = page.get_by_role("tab", name="AICON")
    tab.click()
    expect(tab).to_have_attribute("aria-selected", "true")
    expect(page.locator("#panel-aicon")).to_be_visible()
    expect(page.locator("#panel-i-smile")).to_be_hidden()
    tab.press("ArrowDown")
    expect(page.get_by_role("tab", name="AI-RTLS")).to_be_focused()
    expect(page.locator("#panel-rtls")).to_be_visible()


def test_contact_form_validation_and_success(page: Page, base_url):
    page.goto(base_url + "/contact")
    page.get_by_role("button", name="Send message").click()
    alert = page.locator("[data-form-alert]")
    expect(alert).to_be_visible()
    expect(alert).to_be_focused()
    expect(page.locator("#email")).to_have_attribute("aria-invalid", "true")

    page.get_by_label("Full name").fill("Grace Hopper")
    page.get_by_label("Email address").fill("grace@example.com")
    page.get_by_label("Company name").fill("Compilers Inc")
    page.get_by_label("Subject").select_option("general")
    page.get_by_role("textbox", name="Message").fill("Please tell us more about IGO's testing services.")
    page.get_by_label("I have read the privacy policy").check()
    page.get_by_role("button", name="Send message").click()
    success = page.locator("[data-form-success]")
    expect(success).to_be_visible()
    expect(success).to_contain_text("Message sent")
    expect(page.locator("[data-dev-note]")).to_be_visible()


def test_contact_prefill_from_demo_link(page: Page, base_url):
    page.goto(base_url + "/products/i-perform")
    page.get_by_role("link", name="Request a demo").first.click()
    expect(page.get_by_label("Subject")).to_have_value("demo")
    expect(page.get_by_label("Product or service")).to_have_value("product:i-perform")


@pytest.mark.parametrize("width", WIDTHS)
def test_no_horizontal_overflow(page: Page, base_url, width):
    page.set_viewport_size({"width": width, "height": 900})
    for path in PAGES:
        page.goto(base_url + path)
        overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, f"{path} overflows by {overflow}px at {width}px"


def test_reduced_motion_shows_content_immediately(browser, base_url):
    ctx = browser.new_context(reduced_motion="reduce")
    page = ctx.new_page()
    page.goto(base_url + "/")
    expect(page.locator("#hero-title")).to_be_visible()
    opacity = page.locator("[data-hero='lead']").evaluate("e => getComputedStyle(e).opacity")
    assert opacity == "1"
    assert page.evaluate("document.documentElement.classList.contains('reduced-motion')")
    assert page.evaluate("!window.igoLenis"), "smooth scrolling must be disabled"
    ctx.close()


def test_works_without_javascript(browser, base_url):
    ctx = browser.new_context(java_script_enabled=False, viewport={"width": 375, "height": 812})
    page = ctx.new_page()
    page.goto(base_url + "/")
    expect(page.locator("#hero-title")).to_be_visible()
    expect(page.locator("[data-hero='lead']")).to_have_css("opacity", "1")
    expect(page.get_by_role("link", name="Careers").first).to_be_visible()
    page.goto(base_url + "/#products")
    expect(page.locator("#panel-aicon")).to_be_visible()  # all product panels shown
    ctx.close()


def test_skip_link(page: Page, base_url):
    page.goto(base_url + "/about")
    page.keyboard.press("Tab")
    skip = page.get_by_role("link", name="Skip to main content")
    expect(skip).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#main")).to_be_focused()


def test_404_page(page: Page, base_url):
    resp = page.goto(base_url + "/missing-page")
    assert resp.status == 404
    expect(page.locator("h1")).to_have_text("We couldn't find that page")


def test_legacy_url_redirects_in_browser(page: Page, base_url):
    page.goto(base_url + "/Business%20Intelligence.html")
    expect(page).to_have_url(base_url + "/services/business-intelligence")
