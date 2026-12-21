import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from smtplib import SMTPException
from threading import Barrier

import pytest
from django.core import mail
from django.db import connection
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from kombu.exceptions import OperationalError

from catalog.models import Course
from users import email_login, tasks
from users.models import LoginCode, User

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def email_login_settings(settings):
    settings.BASE_URL = "http://testserver/"
    # The email login only works when CAS is off
    settings.CAS_ENABLED = False


def _ask_for_email(client, email="gaston.lagaffe@ulb.be", next_url=""):
    """Ask for a login email. Return the code and the link path in it."""
    response = client.post(reverse("email_login"), {"email": email, "next": next_url})
    assert response.status_code == 302
    assert response.url == reverse("email_login_code")

    message = mail.outbox[-1]
    assert message.to == [email]
    assert message.from_email == "DocHub <contact@dochub.be>"
    code = re.search(r"\b(\d{6})\b", message.subject).group(1)
    link = re.search(r"http://testserver(/login/email/link/#[\w-]{43})", message.body)
    return code, link.group(1)


@pytest.mark.parametrize(
    ("email", "expected"),
    [
        ("gaston.lagaffe@ulb.be", True),
        ("gaston.lagaffe@ulb.ac.be", True),
        ("gaston@gmail.com", False),
        ("gaston@fake-ulb.be", False),
        ("gaston@student.ulb.be", False),
        ("@ulb.be", False),
    ],
)
def test_is_ulb_email(email, expected):
    assert email_login.is_ulb_email(email) is expected


@pytest.mark.parametrize(
    ("email", "expected"),
    [
        (" Gaston.Lagaffe@ULB.be ", "gaston.lagaffe@ulb.be"),
        ("gaston+dochub@ulb.be", "gaston@ulb.be"),
        ("gaston+a+b@ulb.ac.be", "gaston@ulb.ac.be"),
        ("+dochub@ulb.be", "@ulb.be"),
    ],
)
def test_normalize_email(email, expected):
    assert email_login.normalize_email(email) == expected


def test_plus_address_logs_in_to_the_same_account(client):
    user = User.objects.create_user(
        netid="glagaff", email="gaston.lagaffe@ulb.be", first_name="Gaston"
    )

    response = client.post(
        reverse("email_login"), {"email": "Gaston.Lagaffe+dochub@ulb.be"}
    )

    assert response.status_code == 302
    assert mail.outbox[-1].to == ["gaston.lagaffe@ulb.be"]
    code = re.search(r"\b(\d{6})\b", mail.outbox[-1].subject).group(1)
    client.post(reverse("email_login_code"), {"code": code})
    assert client.session["_auth_user_id"] == str(user.pk)


def test_guess_name():
    assert email_login.guess_name("gaston.lagaffe@ulb.be") == ("Gaston", "Lagaffe")
    assert email_login.guess_name("jean.de.la.fontaine@ulb.be") == (
        "Jean",
        "De La Fontaine",
    )
    assert email_login.guess_name("glagaff@ulb.be") == ("glagaff", "")


def test_login_goes_to_the_home_page_form_when_cas_is_off(client, settings):
    settings.CAS_ENABLED = False
    response = client.get(reverse("login"), {"next": "/catalog/"})
    assert response.status_code == 302
    assert response.url == "/?next=%2Fcatalog%2F"

    html = client.get(response.url).content.decode()
    assert 'name="next" value="/catalog/"' in html


def test_email_login_page_alone_goes_to_the_home_page(client):
    response = client.get(reverse("email_login"), {"next": "/catalog/"})
    assert response.url == "/?next=%2Fcatalog%2F"


def test_login_goes_to_cas_when_cas_is_on(client, settings):
    settings.CAS_ENABLED = True
    response = client.get(reverse("login"))
    assert response.url.startswith("https://auth.ulb.be/login")


@pytest.mark.parametrize("cas_enabled", [True, False])
def test_cas_login_always_goes_to_cas(client, settings, cas_enabled):
    settings.CAS_ENABLED = cas_enabled
    response = client.get(reverse("cas_login"), {"next": "/catalog/"})
    assert response.url.startswith("https://auth.ulb.be/login")
    assert response.cookies["next_url"].value == "/catalog/"


def test_email_login_does_not_work_when_cas_is_on(client, settings, mailoutbox):
    code, link = _ask_for_email(client)
    settings.CAS_ENABLED = True

    pages = [
        client.post(reverse("email_login"), {"email": "gaston.lagaffe@ulb.be"}),
        client.post(reverse("email_login_code"), {"code": code}),
        client.get(reverse("email_login_name")),
    ]

    for response in [client.get(link), _confirm_link(client, link)]:
        assert response.url == reverse("login") + "#cas"
    assert [page.url for page in pages] == [reverse("login")] * len(pages)
    assert "_auth_user_id" not in client.session
    assert len(mailoutbox) == 1  # only the one sent while CAS was off
    assert not LoginCode.objects.get().used


def test_home_page_has_the_email_field_when_cas_is_off(client, settings):
    settings.CAS_ENABLED = False
    html = client.get(reverse("index")).content.decode()
    assert 'action="/login/email/"' in html
    assert 'name="email"' in html
    # The CAS button stays, but goes to cas_login.
    assert f'href="{reverse("cas_login")}"' in html
    assert "auth.ulb.be" in html


def test_home_page_has_the_cas_button_when_cas_is_on(client, settings):
    settings.CAS_ENABLED = True
    html = client.get(reverse("index")).content.decode()
    assert 'href="/login"' in html
    assert 'name="email"' not in html


def test_login_wall_keeps_the_page_to_open(client, settings):
    """The login wall of a course sends the student back to the course."""
    settings.CAS_ENABLED = False
    course = Course.objects.create(name="Swag", slug="swag-h042")
    url = course.get_absolute_url()

    html = client.get(url).content.decode()

    assert f'name="next" value="{url}"' in html


def test_invalid_address_message_uses_tu(client, mailoutbox):
    response = client.post(reverse("email_login"), {"email": "pas-une-adresse"})
    html = response.content.decode()
    assert "Saisis une adresse email valide" in html
    assert "Saisissez" not in html
    assert mailoutbox == []


def test_refuses_an_address_outside_ulb(client, mailoutbox):
    response = client.post(reverse("email_login"), {"email": "gaston@gmail.com"})
    assert response.status_code == 200
    assert "adresse ULB" in response.content.decode()
    assert mailoutbox == []


def test_code_logs_in_a_new_user(client):
    code, _ = _ask_for_email(client, next_url="/catalog/")

    response = client.post(reverse("email_login_code"), {"code": code})

    # A new user must check the name that we guessed
    assert response.status_code == 302
    assert response.url == reverse("email_login_name") + "?next=%2Fcatalog%2F"
    user = User.objects.get()
    assert user.email == "gaston.lagaffe@ulb.be"
    assert user.netid == "email:gaston.lagaffe@ulb.be"
    assert user.has_placeholder_netid
    assert (user.first_name, user.last_name) == ("Gaston", "Lagaffe")
    assert client.session["_auth_user_id"] == str(user.pk)

    response = client.post(
        reverse("email_login_name"),
        {"first_name": "Gaston", "last_name": "Lagaffe-Prunelle", "next": "/catalog/"},
    )
    assert response.status_code == 302
    assert response.url == "/catalog/"
    user.refresh_from_db()
    assert user.last_name == "Lagaffe-Prunelle"


def test_name_changes_close_24_hours_after_creation(client, monkeypatch):
    user = User.objects.create_user(
        netid="glagaff", email="gaston.lagaffe@ulb.be", first_name="Gaston"
    )
    client.force_login(user)
    url = reverse("email_login_name")
    cutoff = user.created + timedelta(hours=24)
    monkeypatch.setattr(timezone, "now", lambda: cutoff - timedelta(seconds=1))
    assert client.get(url).status_code == 200
    assert (
        client.post(url, {"first_name": "Gaston", "last_name": "Lagaffe"}).status_code
        == 302
    )

    # Saving a correction or leaving the form open cannot extend the window.
    monkeypatch.setattr(timezone, "now", lambda: cutoff)
    assert client.get(url).status_code == 403
    response = client.post(url, {"first_name": "Another", "last_name": "Student"})
    assert response.status_code == 403
    user.refresh_from_db()
    assert user.name == "Gaston Lagaffe"


def test_code_can_have_spaces(client):
    code, _ = _ask_for_email(client)

    response = client.post(
        reverse("email_login_code"), {"code": f" {code[:3]} {code[3:]} "}
    )

    assert response.status_code == 302
    assert "_auth_user_id" in client.session


def test_code_that_is_not_6_digits_does_not_count_as_an_attempt(client):
    _ask_for_email(client)

    response = client.post(reverse("email_login_code"), {"code": "12345a"})

    assert "6 chiffres" in response.content.decode()
    assert LoginCode.objects.get().attempts == 0


def test_code_finds_a_user_with_another_case(client):
    user = User.objects.create_user(
        netid="glagaff", email="Gaston.Lagaffe@ulb.ac.be", first_name="Gaston"
    )
    code, _ = _ask_for_email(client, "gaston.lagaffe@ulb.ac.be")

    response = client.post(reverse("email_login_code"), {"code": code})

    assert response.status_code == 302
    assert User.objects.count() == 1
    assert client.session["_auth_user_id"] == str(user.pk)


def test_code_does_not_log_in_to_a_user_in_the_other_ulb_domain(client):
    """The same name in the other ULB domain can be a different person."""
    other = User.objects.create_user(
        netid="glagaff", email="gaston.lagaffe@ulb.ac.be", first_name="Gaston"
    )
    code, _ = _ask_for_email(client, "gaston.lagaffe@ulb.be")

    client.post(reverse("email_login_code"), {"code": code})

    assert User.objects.count() == 2
    assert client.session["_auth_user_id"] != str(other.pk)


def test_code_takes_the_oldest_user_when_two_differ_only_by_case(client):
    oldest = User.objects.create_user(
        netid="glagaff", email="Gaston.Lagaffe@ulb.be", first_name="Gaston"
    )
    User.objects.create_user(
        netid="glag0001", email="gaston.lagaffe@ulb.be", first_name="Gaston"
    )
    code, _ = _ask_for_email(client, "gaston.lagaffe@ulb.be")

    client.post(reverse("email_login_code"), {"code": code})

    assert client.session["_auth_user_id"] == str(oldest.pk)


def test_wrong_code_does_not_log_in(client):
    code, _ = _ask_for_email(client)
    wrong = "000000" if code != "000000" else "111111"

    response = client.post(reverse("email_login_code"), {"code": wrong})

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session
    assert LoginCode.objects.get().attempts == 1
    html = response.content.decode()
    assert "Il te reste 4 essais" in html
    assert 'aria-invalid="true"' in html
    # The field starts empty for the next code
    assert f'value="{wrong}"' not in html


def test_code_stops_working_after_too_many_attempts(client):
    code, _ = _ask_for_email(client)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(email_login.MAX_ATTEMPTS):
        client.post(reverse("email_login_code"), {"code": wrong})

    response = client.post(reverse("email_login_code"), {"code": code})

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session
    # The page says to ask for a new code, and has no code field anymore
    html = response.content.decode()
    assert "Recevoir un nouveau code" in html
    assert 'name="code"' not in html


def test_code_stops_working_after_15_minutes(client):
    code, _ = _ask_for_email(client)
    LoginCode.objects.update(created=timezone.now() - timedelta(minutes=16))

    response = client.post(reverse("email_login_code"), {"code": code})

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_code_page_without_a_request_goes_back(client):
    response = client.get(reverse("email_login_code"))
    assert response.url == reverse("index")


def _confirm_link(client, link):
    path, token = link.split("#")
    return client.post(path, {"token": token, "confirm": "yes"})


def test_opening_the_link_does_not_use_it(client):
    _, link = _ask_for_email(client)
    path, token = link.split("#")
    assert path == reverse("email_login_link")
    landing = client.get(link)
    assert token not in landing.content.decode()
    assert token not in landing.wsgi_request.get_full_path()
    for response in [
        landing,
        client.post(path, {"token": token}),
        client.post(path, {"token": token}),
    ]:
        assert response.status_code == 200
        assert "no-store" in response["Cache-Control"]
        assert response["Referrer-Policy"] == "same-origin"
        assert "plausible" not in response.content.decode()
    assert "gaston.lagaffe@ulb.be" in response.content.decode()
    assert "_auth_user_id" not in client.session
    assert not LoginCode.objects.get().used


def test_link_logs_in_in_another_browser(client):
    _, link = _ask_for_email(client, next_url="/catalog/")
    phone = Client()

    response = _confirm_link(phone, link)

    assert response.status_code == 302
    assert response.url.startswith(reverse("email_login_name"))
    assert "_auth_user_id" in phone.session

    # The link works only once, and the code with it
    assert _confirm_link(Client(), link).status_code == 410


def test_code_stops_working_when_the_link_is_used(client):
    code, link = _ask_for_email(client)
    _confirm_link(Client(), link)

    response = client.post(reverse("email_login_code"), {"code": code})

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_unknown_link(client):
    response = client.post(reverse("email_login_link"), {"token": "nope"})
    assert response.status_code == 410


def test_too_many_emails_for_one_address(client, mailoutbox):
    for _ in range(email_login.MAX_EMAILS_PER_ADDRESS_PER_HOUR):
        _ask_for_email(client)
        LoginCode.objects.update(created=timezone.now() - timedelta(minutes=2))

    response = client.post(
        reverse("email_login"), {"email": "Gaston.Lagaffe+tag@ULB.BE"}
    )

    assert response.status_code == 200
    assert "plusieurs emails" in response.content.decode()
    assert len(mailoutbox) == email_login.MAX_EMAILS_PER_ADDRESS_PER_HOUR

    # The same local part in the other domain can belong to someone else.
    _ask_for_email(client, "gaston.lagaffe@ulb.ac.be")


def test_smtp_error_is_shown_kindly(client, monkeypatch, mailoutbox):
    def broken_send_mail(**kwargs):
        raise SMTPException("nope")

    monkeypatch.setattr(email_login, "send_mail", broken_send_mail)
    response = client.post(reverse("email_login"), {"email": "gaston.lagaffe@ulb.be"})

    assert "pas de ta faute" in client.get(response.url).content.decode()
    assert LoginCode.objects.get().delivery_failed
    assert not mailoutbox
    with pytest.raises(email_login.ResendTooSoon):
        email_login.reserve_login_email("Gaston.Lagaffe+tag@ulb.be", "other")


@pytest.mark.parametrize(
    "next_url", ["https://evil.example/", "//evil.example/", "javascript:alert(1)"]
)
def test_next_url_must_stay_on_dochub(client, next_url):
    User.objects.create_user(
        netid="glagaff", email="gaston.lagaffe@ulb.be", first_name="Gaston"
    )
    code, _ = _ask_for_email(client, next_url=next_url)

    response = client.post(reverse("email_login_code"), {"code": code})

    assert response.url == "/"


def test_old_codes_are_deleted(client):
    _ask_for_email(client, "fantasio@ulb.be")
    LoginCode.objects.update(created=timezone.now() - timedelta(days=2))

    _ask_for_email(client)

    assert list(LoginCode.objects.values_list("email", flat=True)) == [
        "gaston.lagaffe@ulb.be"
    ]


def test_database_has_no_code_or_token(client):
    code, link = _ask_for_email(client)
    token = link.split("#")[1]
    login_code = LoginCode.objects.get()
    assert code not in login_code.code_hash
    assert token not in login_code.token_hash


def test_resend_delay_ignores_case_tags_and_source(client, mailoutbox):
    code, _ = _ask_for_email(client)
    response = Client(REMOTE_ADDR="192.0.2.1").post(
        reverse("email_login"), {"email": "Gaston.Lagaffe+tag@ulb.be"}
    )
    assert "une minute" in response.content.decode()
    assert len(mailoutbox) == 1
    client.post(reverse("email_login_code"), {"code": code})
    assert "_auth_user_id" in client.session


def test_source_trust_boundary(rf):
    def source(peer, forwarded=""):
        return email_login.source_hash(
            rf.get("/", REMOTE_ADDR=peer, HTTP_X_FORWARDED_FOR=forwarded)
        )

    direct = source("192.0.2.1")
    assert source("192.0.2.1", "192.0.2.2") == direct
    assert source("", "192.0.2.1") == direct
    assert source("", "192.0.2.2") != direct
    assert source("", "192.0.2.1, 192.0.2.2") == source("", "invalid")
    assert source("::ffff:192.0.2.1") == direct
    assert source("2001:db8::1") == source("2001:db8::2")
    assert source("2001:db8::1") != source("2001:db8:0:1::1")


def test_ip_and_global_windows(monkeypatch):
    monkeypatch.setattr(email_login, "MAX_EMAILS_PER_IP_PER_MINUTE", 1)
    monkeypatch.setattr(email_login, "MAX_EMAILS_PER_IP_PER_HOUR", 2)
    monkeypatch.setattr(email_login, "MAX_EMAILS_PER_HOUR", 3)
    reserve = email_login.reserve_login_email
    reserve("one@ulb.be", "a")
    with pytest.raises(email_login.TooManyEmails):
        reserve("two@ulb.be", "a")
    LoginCode.objects.update(created=timezone.now() - timedelta(minutes=2))
    reserve("two@ulb.be", "a")
    LoginCode.objects.update(created=timezone.now() - timedelta(minutes=2))
    with pytest.raises(email_login.TooManyEmails):
        reserve("three@ulb.be", "a")
    reserve("three@ulb.be", "b")
    with pytest.raises(email_login.TooManyEmails):
        reserve("four@ulb.be", "c")
    LoginCode.objects.update(created=timezone.now() - timedelta(hours=1))
    reserve("four@ulb.be", "a")


def test_broker_failure_counts(client, monkeypatch):
    def offline(**kwargs):
        raise OperationalError("offline")

    monkeypatch.setattr(tasks.send_login_email, "apply_async", offline)
    response = client.post(reverse("email_login"), {"email": "one@ulb.be"})
    assert "Envoi" in client.get(response.url).content.decode()
    assert LoginCode.objects.get().delivery_failed


def test_worker_claims_once_and_skips_stale_jobs(mailoutbox):
    job = email_login.reserve_login_email("one@ulb.be", "a")
    assert not email_login.use_code(job, "000000")
    tasks.send_login_email(job.pk)
    tasks.send_login_email(job.pk)
    stale = email_login.reserve_login_email("two@ulb.be", "a")
    LoginCode.objects.update(created=timezone.now() - timedelta(minutes=16))
    tasks.send_login_email(stale.pk)
    assert len(mailoutbox) == 1


@pytest.mark.postgresql
@pytest.mark.django_db(transaction=True)
def test_concurrent_reservations_cannot_exceed_global_limit(monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL advisory locks")
    monkeypatch.setattr(email_login, "MAX_EMAILS_PER_HOUR", 1)
    barrier = Barrier(4)

    def reserve(i):
        try:
            barrier.wait(timeout=5)
            email_login.reserve_login_email(f"user{i}@ulb.be", str(i))
        except email_login.TooManyEmails:
            return False
        finally:
            connection.close()
        return True

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(reserve, range(4))) == 1
    assert LoginCode.objects.count() == 1


def test_pending_delivery_does_not_consume_attempts(client, monkeypatch, mailoutbox):
    queued = []
    monkeypatch.setattr(
        tasks.send_login_email, "apply_async", lambda **kw: queued.append(kw)
    )
    response = client.post(reverse("email_login"), {"email": "one@ulb.be"})
    job = LoginCode.objects.get()
    assert queued[0]["args"] == [job.pk]
    assert not mailoutbox
    pending = client.post(response.url, {"code": "123456"})
    assert "en cours" in pending.content.decode()
    assert LoginCode.objects.get().attempts == 0
    LoginCode.objects.update(created=timezone.now() - timedelta(minutes=16))
    assert "Recevoir un nouveau code" in client.get(response.url).content.decode()


@pytest.mark.playwright
@pytest.mark.django_db(transaction=True)
def test_browser_previews_fragment_then_confirms(
    browser, browser_settings, live_server, client, settings
):
    settings.BASE_URL = live_server.url
    client.post(reverse("email_login"), {"email": "alice@ulb.be"})
    link = next(
        line
        for line in mail.outbox[-1].body.splitlines()
        if line.startswith(live_server.url)
    )
    token = link.split("#")[1]
    page = browser.new_page()
    requests = []
    page.on(
        "request",
        lambda request: requests.append(
            (request.url, request.headers.get("referer", ""))
        ),
    )
    page.route("https://**/*", lambda route: route.abort())
    try:
        page.goto(link)
        button = page.get_by_role("button", name="Me connecter")
        button.wait_for(timeout=5000)
        assert page.url == live_server.url + reverse("email_login_link")
        assert "alice@ulb.be" in page.locator("body").inner_text()
        assert not LoginCode.objects.get().used
        assert all("plausible" not in url for url, _ in requests)
        button.click()
        page.wait_for_url("**/login/email/name/**", timeout=5000)
        assert LoginCode.objects.get().used
        assert all(
            token not in url and token not in referrer for url, referrer in requests
        )
    finally:
        page.close()
