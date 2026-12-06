"""Admin dashboard in a real browser. Run: pytest -m e2e"""

from __future__ import annotations

import io

import pytest
from PIL import Image
from playwright.sync_api import Page, expect

from tests.e2e.conftest import E2E_ADMIN

pytestmark = pytest.mark.e2e


def sign_in(page: Page, base_url: str) -> None:
    page.goto(base_url + "/admin")
    expect(page).to_have_url(base_url + "/admin/login?next=/admin")
    page.get_by_label("Email address").fill(E2E_ADMIN["email"])
    page.get_by_label("Password", exact=True).fill(E2E_ADMIN["password"])
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", level=1)).to_contain_text("Welcome back")


def test_create_publish_and_trash_vacancy(page: Page, base_url):
    page.set_viewport_size({"width": 1366, "height": 900})
    sign_in(page, base_url)
    page.get_by_role("link", name="New vacancy").first.click()
    page.get_by_label("Job title").fill("Data Engineer")
    expect(page.get_by_label("Web address")).to_have_value("data-engineer")  # filled from the title
    page.get_by_label("Summary").fill("Build data pipelines for terminal analytics and reporting.")
    page.get_by_label("Responsibilities").fill("Design ETL jobs\nMaintain the data warehouse")
    page.locator("#skills").fill("Python\nSQL")
    page.get_by_role("button", name="Publish").click()
    expect(page.locator(".admin-alert--success")).to_contain_text("Vacancy published")

    public = page.context.new_page()
    public.goto(base_url + "/careers/data-engineer")
    expect(public.locator("h1")).to_have_text("Data Engineer")
    expect(public.get_by_text("Maintain the data warehouse")).to_be_visible()

    page.once("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Move to trash").click()
    expect(page.locator(".admin-alert--success")).to_contain_text("moved to the trash")
    assert public.goto(base_url + "/careers/data-engineer").status == 404


def test_validation_errors_are_announced(page: Page, base_url):
    sign_in(page, base_url)
    page.goto(base_url + "/admin/careers/new")
    page.get_by_role("button", name="Publish").click()
    summary = page.locator("[data-focus-on-load]")
    expect(summary).to_be_visible()
    expect(summary).to_be_focused()
    expect(page.get_by_label("Job title")).to_have_attribute("aria-invalid", "true")


def test_publish_news_with_image(page: Page, base_url, tmp_path):
    sign_in(page, base_url)
    img = tmp_path / "cover.png"
    buf = io.BytesIO()
    Image.new("RGB", (1280, 720), (18, 51, 110)).save(buf, "PNG")
    img.write_bytes(buf.getvalue())
    page.goto(base_url + "/admin/news/new")
    page.locator("#title").fill("New terminal analytics release")
    page.get_by_label("Summary").fill("IGO has released new analytics features for terminal operations teams.")
    page.get_by_label("Article text").fill("First paragraph.\n\nSecond paragraph.")
    page.get_by_label("Upload an image").set_input_files(str(img))
    expect(page.locator("#cover-preview")).to_be_visible()
    page.get_by_label("Image description").fill("Navy blue placeholder graphic")
    page.get_by_role("button", name="Publish").click()
    expect(page.locator(".admin-alert--success")).to_contain_text("Article published")
    public = page.context.new_page()
    public.goto(base_url + "/news/new-terminal-analytics-release")
    expect(public.get_by_alt_text("Navy blue placeholder graphic")).to_be_visible()


@pytest.mark.parametrize("width", [375, 768, 1366])
def test_admin_layout_has_no_horizontal_overflow(page: Page, base_url, width):
    page.set_viewport_size({"width": width, "height": 860})
    sign_in(page, base_url)
    for path in ("/admin", "/admin/careers", "/admin/careers/new", "/admin/news", "/admin/news/new",
                 "/admin/leadership", "/admin/leadership/new", "/admin/users", "/admin/activity", "/admin/account"):
        page.goto(base_url + path)
        overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, f"{path} overflows by {overflow}px at {width}px"


def test_mobile_admin_menu(page: Page, base_url):
    page.set_viewport_size({"width": 390, "height": 844})
    sign_in(page, base_url)
    page.get_by_role("button", name="Open menu").click()
    nav = page.locator("#admin-nav")
    expect(nav.get_by_role("link", name="Careers")).to_be_visible()
    nav.get_by_role("link", name="Careers").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Careers")
