"""Walk through DocHub in a real browser and take a screenshot of each page.

This is not a test: it is a tool to look at the site. See visual/README.md.

    uv run pytest -m screenshots visual/
"""

import os
import re
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

import pytest
from django.conf import settings as django_settings
from django.test.signals import template_rendered
from django.urls import reverse

from users.models import User
from visual.seed import FILES, Seed, seed

# Skip cleanly if the optional playwright package is not installed (e.g. CI).
pytest.importorskip("playwright.sync_api")

pytestmark = [pytest.mark.screenshots, pytest.mark.network]

OUT = Path(
    os.environ.get("SCREENSHOTS_DIR", django_settings.BASE_DIR / "screenshots" / "tour")
)
VIEWPORT = {"width": 1440, "height": 900}


class Tour:
    """One browser page, and a folder for its screenshots."""

    def __init__(self, page, base_url: str, directory: Path):
        self.page = page
        self.base_url = base_url
        self.directory = directory

    def go(self, path: str) -> None:
        self.page.goto(self.base_url + path)

    def shot(self, name: str, path: str | None = None, full_page: bool = True) -> None:
        """Open `path` (or stay on the current page), then save a screenshot."""
        if path is not None:
            self.go(path)
        self.page.wait_for_load_state("networkidle")
        # Wait for the web fonts, or some shots use the fallback font.
        self.page.evaluate("document.fonts.ready.then(() => true)")
        if full_page:
            # A click can scroll the page, and a full-page shot then draws the
            # sticky navbar where the scroll left it.
            self.page.evaluate("window.scrollTo(0, 0)")
        self.page.screenshot(path=self.directory / f"{name}.png", full_page=full_page)

    def wait_for_pdf(self) -> None:
        """Wait until pdf.js has drawn the first page (it comes from a CDN),
        and the "Chargement en cours" loader has faded out."""
        self.page.wait_for_function(
            """() => {
                const viewer = document.querySelector("[data-controller=viewer]");
                const loader = viewer?.querySelector(".loader");
                return viewer?.querySelector("canvas")?.width > 0
                    && getComputedStyle(loader).opacity === "0";
            }""",
            timeout=15_000,
        )


@pytest.fixture
def data(browser_settings) -> Seed:
    # browser_settings first: it moves MEDIA_ROOT to a temporary folder.
    return seed()


@pytest.fixture
def tour(request, browser, browser_settings, client, live_server):
    """Opens a Tour as `user` (None for a visitor).

    The shots go to a folder named after the test: test_student_pages
    writes to OUT/student/pages/.
    """
    directory = OUT / request.node.name.removeprefix("test_").replace("_", "/")
    shutil.rmtree(directory, ignore_errors=True)
    directory.mkdir(parents=True)

    @contextmanager
    def open_tour(user: User | None) -> Iterator[Tour]:
        with browser.new_context(viewport=VIEWPORT) as context:
            if user is not None:
                # Same trick as the logged_in_page fixture: no CAS, a session cookie.
                client.force_login(user)
                name = browser_settings.SESSION_COOKIE_NAME
                context.add_cookies(
                    [
                        {
                            "name": name,
                            "value": client.cookies[name].value,
                            "url": live_server.url,
                        }
                    ]
                )
            yield Tour(context.new_page(), live_server.url, directory)

    return open_tour


@pytest.fixture(scope="session", autouse=True)
def template_report(request) -> Iterator[None]:
    """Write OUT/templates.txt: which templates the tour shows, and which it never does.

    Only after a full tour: a run with -k would list the pages it skipped.
    """
    seen: set[str] = set()

    def record(sender, template, **kwargs):
        # A {% partial %} is named after the partial: take its file instead.
        name = template.origin.template_name or template.name
        if name:
            seen.add(name.split("#")[0])

    template_rendered.connect(record)
    yield
    template_rendered.disconnect(record)

    tour_tests = [name for name in globals() if name.startswith("test_")]
    if len(request.session.items) < len(tour_tests) or request.session.testsfailed:
        return

    all_templates = sorted(
        str(path.relative_to(folder))
        for folder in django_settings.BASE_DIR.glob("*/templates")
        for path in folder.rglob("*.html")
    )
    missing = [
        name
        for name in all_templates
        if name not in seen and "/icons/" not in f"/{name}"
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "templates.txt").write_text(
        f"{len(all_templates) - len(missing)} of {len(all_templates)} templates shown "
        "(icons count as shown).\n\nNever shown:\n"
        + "".join(f"  {name}\n" for name in missing)
    )


def test_visitor(tour, data):
    """Someone who is not logged in."""
    with tour(None) as t:
        t.shot("landing", "/")
        t.shot("login", reverse("syslogin"))
        t.shot("course", data.course.get_absolute_url())
        t.shot("document", reverse("document_show", args=[data.document.pk]))
        t.shot("not-found", "/cette-page-n-existe-pas/")


def test_newcomer(tour, data):
    """A first login, then the four onboarding steps of the home page."""
    course = data.course
    with tour(data.newcomer) as t:
        t.shot("1-first-login", "/")

        # Step 1: visit a course.
        t.go(course.get_absolute_url())
        t.shot("2-course-seen", "/")

        # Step 2: follow it.
        t.go(course.get_absolute_url())
        t.page.get_by_role("button", name="Suivre ce cours").click()
        t.shot("3-course-followed", "/")

        # Step 3: like a document.
        t.go(reverse("document_show", args=[data.other_document.pk]))
        t.page.get_by_role("button", name="Ce doc m'a aidé").click()
        t.shot("4-document-liked", "/")

        # Step 4: share a document. Submit the form itself: the fields stay
        # hidden until Stimulus (from a CDN) has seen the file.
        t.go(reverse("document_put", args=[course.slug]))
        t.page.locator("#id_file").set_input_files(
            FILES / "2page_first_almost_empty.pdf"
        )
        t.page.locator("#document-upload").evaluate("form => form.submit()")
        t.page.wait_for_url(t.base_url + course.get_absolute_url())
        t.shot("5-document-shared", "/")

        # A few weeks later: no welcome, no checklist.
        User.objects.filter(pk=data.newcomer.pk).update(
            created=data.newcomer.created - timedelta(days=30)
        )
        t.shot("6-regular", "/")
        assert "onboarding-grid" not in t.page.content()


def test_student_pages(tour, data):
    """A regular student, browsing."""
    with tour(data.student) as t:
        t.shot("home", "/")
        t.page.locator(".user-menu summary").click()
        t.shot("user-menu", full_page=False)

        t.shot("catalog", reverse("catalog:finder_root"))
        # Open the first entry of the last column, twice: a faculty, then a program.
        first_entry = ".finder-col-current .finder-item:not(.finder-hint) a"
        t.page.locator(first_entry).first.click()
        t.shot("catalog-faculty")
        t.page.locator(first_entry).first.click()
        t.shot("catalog-program")
        # The search lives in the top bar: type, and the results open below it.
        t.go("/")
        t.page.locator(".search-bar input").press_sequentially("math")
        t.page.locator(".search-results li").first.wait_for()
        t.shot("search", full_page=False)

        t.shot("course", data.course.get_absolute_url())
        t.shot("course-empty", data.empty_course.get_absolute_url())
        t.shot("course-archived", data.archived_course.get_absolute_url())

        t.shot("moderation-about", reverse("moderation_about"))
        t.shot("moderation-logs", reverse("public_logs"))
        t.shot("representative-request", reverse("representative_request"))


def test_student_documents(tour, data):
    """A regular student, reading: every state of the document page."""
    with tour(data.student) as t:
        # Hold the PDF back, to see the page while it loads.
        held = []
        released = False

        def hold(route):
            if released:
                route.continue_()
            else:
                held.append(route)

        t.page.route(re.compile(r"/documents/\d+/pdf"), hold)
        t.go(reverse("document_show", args=[data.document.pk]))
        while not held:
            t.page.wait_for_timeout(50)
        t.page.evaluate("document.fonts.ready.then(() => true)")
        # Half-way, as the viewer's onProgress would set it: the held PDF never
        # arrives in parts, so the bar would stay empty.
        t.page.locator("[data-viewer-target=loader]").evaluate(
            "bar => bar.setAttribute('value', 50)"
        )
        t.page.screenshot(path=t.directory / "document-loading.png")
        released = True
        for route in held:
            route.continue_()
        t.wait_for_pdf()
        # Only the window: pdf.js draws the other pages when they scroll into view.
        t.shot("document", full_page=False)

        # Someone else's document: like it, then report it.
        t.go(reverse("document_show", args=[data.other_document.pk]))
        t.wait_for_pdf()
        t.page.locator(".like-btn").click()
        t.page.locator(".like-btn[aria-pressed=true]").wait_for()
        t.shot("document-liked", full_page=False)
        t.page.get_by_role("link", name="Signaler", exact=True).click()
        t.page.locator("#reportDialog[open]").wait_for()
        t.page.get_by_text("Problème de lisibilité").click()
        t.page.locator("#reportDialog textarea").fill("Les pages 2 et 3 sont floues.")
        t.shot("document-report", full_page=False)
        # Sending it brings back the document, with a flash message on top.
        t.page.locator("#reportDialog").get_by_role("button", name="Envoyer").click()
        t.page.locator(".announcement").wait_for()
        t.wait_for_pdf()
        t.shot("document-reported", full_page=False)

        t.go(reverse("document_show", args=[data.archived_document.pk]))
        t.wait_for_pdf()
        t.shot("document-archived", full_page=False)
        t.shot(
            "document-error", reverse("document_show", args=[data.error_document.pk])
        )
        t.shot(
            "document-unconvertible",
            reverse("document_show", args=[data.unconvertible_document.pk]),
        )
        t.shot(
            "document-processing",
            reverse("document_show", args=[data.processing_document.pk]),
        )
        t.shot("document-edit", reverse("document_edit", args=[data.document.pk]))


def test_student_uploads(tour, data, tmp_path):
    """A regular student, sharing one file, then a whole folder."""
    with tour(data.student) as t:
        t.shot("upload", reverse("document_upload"))
        t.shot("upload-course", reverse("document_put", args=[data.course.slug]))
        # Step 2: once a file is picked, the title, description and tags show.
        t.page.locator("#id_file").set_input_files(FILES / "3pages.pdf")
        t.page.locator("[data-upload-target=form]").wait_for()
        # Pick two tags in the Tom Select dropdown, then close it.
        t.page.locator(".ts-control").click()
        for name in ("examen", "officiel"):
            t.page.locator(".ts-dropdown .option", has_text=name).click()
        t.page.keyboard.press("Escape")
        t.shot("upload-course-details")
        # This file is already on DocHub: sending it shows the duplicate error.
        t.page.get_by_role("button", name="Partager dans MATH-S101").click()
        t.page.locator(".upload-error").wait_for()
        t.shot("upload-course-duplicate")

        # Bulk upload: a folder like the ones people have.
        folder = tmp_path / "Anciens_examens"
        (folder / "MATH-S101_Maths").mkdir(parents=True)
        # Files that are not on DocHub yet, or the upload skips them as duplicates.
        shutil.copy(
            FILES / "repaired.pdf", folder / "MATH-S101_Maths" / "Juin_2024.pdf"
        )
        shutil.copy(
            FILES / "warn_to_stdout.pdf", folder / "MATH-S101_Maths" / "Aout_2024.pdf"
        )
        (folder / "Tableau.xlsx").write_bytes(b"not really a spreadsheet")
        t.go(reverse("document_bulk_upload"))
        t.page.get_by_text("Trucs et astuces").click()
        t.shot("bulk-upload-tips")
        t.page.get_by_role("link", name="Mes fichiers sont prêts").click()
        t.page.locator("input[webkitdirectory]").set_input_files(folder)
        t.page.wait_for_selector(".bulk-summary")
        t.shot("bulk-upload-plan")
        t.page.get_by_role("button", name="Envoyer les 2 fichiers").click()
        t.page.wait_for_selector("[data-status=done]")
        t.shot("bulk-upload-sent")


def test_applicants(tour, data):
    """Students who asked to become moderators."""
    with tour(data.applicant) as t:
        t.shot("request-pending", reverse("representative_request"))
    with tour(data.rejected) as t:
        t.shot("request-refused", reverse("representative_request"))


def test_moderator(tour, data):
    with tour(data.moderator) as t:
        t.shot("home", "/")
        t.shot("moderation-about", reverse("moderation_about"))
        t.shot(
            "edit-other-document",
            reverse("document_edit", args=[data.other_document.pk]),
        )
        t.shot(
            "document-history",
            reverse("moderation_document_history", args=[data.other_document.pk]),
        )
        t.shot("profile", reverse("moderation_profile", args=[data.moderator.netid]))
        t.shot("tree", reverse("moderation_tree"))


def test_admin(tour, data):
    with tour(data.admin) as t:
        t.shot("manage-moderators", reverse("manage_moderators"))
        t.page.fill("#netid", "nobody")
        t.page.evaluate("document.querySelector('.add-moderator-form').requestSubmit()")
        t.shot("manage-moderators-unknown-netid")
        t.shot("stats", reverse("stats"))
