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
    settings.EMAIL_LOGIN_ENABLED = True


def _ask_for_email(client, email="gaston.lagaffe@ulb.be", next_url=""):
    """Request and read the six-digit code."""
    response = client.post(reverse("email_login"), {"email": email, "next": next_url})
    assert response.status_code == 302
    assert response.url == reverse("email_login_code")

    message = mail.outbox[-1]
    assert message.to == [email]
    assert message.from_email == "DocHub <contact@dochub.be>"
    code = re.search(r"\b(\d{6})\b", message.subject).group(1)
    assert code in message.body
    assert "http" not in message.body
    return code


@pytest.fixture
def student():
    return User.objects.create_user(
        netid="glagaff", email="gaston.lagaffe@ulb.be", first_name="Gaston"
    )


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


def test_login_goes_to_the_home_page_form_when_email_is_enabled(client):
    response = client.get(reverse("login"), {"next": "/catalog/"})
    assert response.status_code == 302
    assert response.url == "/?next=%2Fcatalog%2F"

    html = client.get(response.url).content.decode()
    assert 'name="next" value="/catalog/"' in html
    assert 'href="/login/cas?next=%2Fcatalog%2F"' in html


def test_email_login_page_alone_goes_to_the_home_page(client):
    response = client.get(reverse("email_login"), {"next": "/catalog/"})
    assert response.url == "/?next=%2Fcatalog%2F"


def test_login_goes_to_cas_when_email_is_disabled(client, settings):
    settings.EMAIL_LOGIN_ENABLED = False
    response = client.get(reverse("login"))
    assert response.url.startswith("https://auth.ulb.be/login")


@pytest.mark.parametrize("email_enabled", [True, False])
def test_cas_login_always_goes_to_cas(client, settings, email_enabled):
    settings.EMAIL_LOGIN_ENABLED = email_enabled
    response = client.get(reverse("cas_login"), {"next": "/catalog/"})
    assert response.url.startswith("https://auth.ulb.be/login")
    assert response.cookies["next_url"].value == "/catalog/"


def test_email_login_does_not_work_when_email_is_disabled(client, settings, mailoutbox):
    code = _ask_for_email(client)
    settings.EMAIL_LOGIN_ENABLED = False

    pages = [
        client.post(reverse("email_login"), {"email": "gaston.lagaffe@ulb.be"}),
        client.post(reverse("email_login_code"), {"code": code}),
    ]

    assert [page.url for page in pages] == [reverse("login")] * len(pages)
    assert "_auth_user_id" not in client.session
    assert len(mailoutbox) == 1  # only the one sent while email login was enabled
    assert not LoginCode.objects.get().used


def test_home_page_has_the_email_field_when_email_is_enabled(client):
    html = client.get(reverse("index")).content.decode()
    assert 'action="/login/email/"' in html
    assert 'name="email"' in html
    # The CAS button stays, but goes to cas_login.
    assert f'href="{reverse("cas_login")}"' in html
    assert "auth.ulb.be" in html


def test_home_page_has_the_cas_button_when_email_is_disabled(client, settings):
    settings.EMAIL_LOGIN_ENABLED = False
    html = client.get(reverse("index")).content.decode()
    assert 'href="/login"' in html
    assert 'name="email"' not in html


def test_login_wall_keeps_the_page_to_open(client):
    """The login wall of a course sends the student back to the course."""
    course = Course.objects.create(name="Swag", slug="swag-h042")
    url = course.get_absolute_url()

    html = client.get(url).content.decode()

    assert f'name="next" value="{url}"' in html
    assert reverse("cas_login", query={"next": url}) in html


def test_invalid_address_message_uses_tu(client, mailoutbox):
    response = client.post(
        reverse("email_login"), {"email": "pas-une-adresse", "next": "/catalog/"}
    )
    html = response.content.decode()
    assert 'value="pas-une-adresse"' in html
    assert 'name="next" value="/catalog/"' in html
    assert "Saisis une adresse email valide" in html
    assert "Saisissez" not in html
    assert mailoutbox == []


def test_refuses_an_address_outside_ulb(client, mailoutbox):
    response = client.post(reverse("email_login"), {"email": "gaston@gmail.com"})
    assert response.status_code == 200
    assert "adresse ULB" in response.content.decode()
    assert mailoutbox == []


def test_manual_code_logs_in_once_and_keeps_destination(client, student):
    code = _ask_for_email(client, next_url="/catalog/")
    html = client.get(reverse("email_login_code")).content.decode()
    assert 'autocomplete="one-time-code"' in html
    assert 'type="submit"' in html
    assert "main.js" not in html

    response = client.post(reverse("email_login_code"), {"code": code})

    assert response.url == "/catalog/"
    assert client.session["_auth_user_id"] == str(student.pk)
    assert not email_login.use_code(LoginCode.objects.get(), code)


def test_unknown_address_requires_cas_after_verification(client):
    code = _ask_for_email(client, next_url="/catalog/")
    response = client.post(reverse("email_login_code"), {"code": code})

    assert 'href="/login/cas?next=%2Fcatalog%2F"' in response.content.decode()
    assert "_auth_user_id" not in client.session
    assert not User.objects.exists()
    assert LoginCode.objects.get().used


def test_code_can_have_spaces(client, student):
    code = _ask_for_email(client)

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
    code = _ask_for_email(client, "gaston.lagaffe@ulb.ac.be")

    response = client.post(reverse("email_login_code"), {"code": code})

    assert response.status_code == 302
    assert User.objects.count() == 1
    assert client.session["_auth_user_id"] == str(user.pk)


def test_code_does_not_log_in_to_a_user_in_the_other_ulb_domain(client):
    """The same name in the other ULB domain can be a different person."""
    User.objects.create_user(
        netid="glagaff", email="gaston.lagaffe@ulb.ac.be", first_name="Gaston"
    )
    code = _ask_for_email(client, "gaston.lagaffe@ulb.be")

    client.post(reverse("email_login_code"), {"code": code})

    assert User.objects.count() == 1
    assert "_auth_user_id" not in client.session


def test_code_refuses_ambiguous_email(client):
    User.objects.create_user(
        netid="glagaff", email="Gaston.Lagaffe@ulb.be", first_name="Gaston"
    )
    User.objects.create_user(
        netid="glag0001", email="gaston.lagaffe@ulb.be", first_name="Gaston"
    )
    code = _ask_for_email(client, "gaston.lagaffe@ulb.be")

    client.post(reverse("email_login_code"), {"code": code})

    assert "_auth_user_id" not in client.session


def test_wrong_code_does_not_log_in(client):
    code = _ask_for_email(client)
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
    code = _ask_for_email(client)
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
    code = _ask_for_email(client)
    LoginCode.objects.update(created=timezone.now() - timedelta(minutes=16))

    response = client.post(reverse("email_login_code"), {"code": code})

    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_code_page_without_a_request_goes_back(client):
    response = client.get(reverse("email_login_code"))
    assert response.url == reverse("index")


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
    code = _ask_for_email(client, next_url=next_url)

    response = client.post(reverse("email_login_code"), {"code": code})

    assert response.url == "/"


def test_old_codes_are_deleted(client):
    _ask_for_email(client, "fantasio@ulb.be")
    LoginCode.objects.update(created=timezone.now() - timedelta(days=2))

    _ask_for_email(client)

    assert list(LoginCode.objects.values_list("email", flat=True)) == [
        "gaston.lagaffe@ulb.be"
    ]


def test_database_stores_only_a_hash(client):
    code = _ask_for_email(client)
    assert LoginCode.objects.get().code_hash == email_login._hash(code)


def test_resend_delay_ignores_case_tags_and_source(client, mailoutbox, student):
    code = _ask_for_email(client)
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
    monkeypatch.setattr(email_login, "MAX_EMAILS_PER_IP_PER_HOUR", 2)
    monkeypatch.setattr(email_login, "MAX_EMAILS_PER_HOUR", 3)
    reserve = email_login.reserve_login_email
    reserve("one@ulb.be", "a")
    reserve("two@ulb.be", "a")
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


def test_worker_skips_queued_email_when_disabled(settings, mailoutbox):
    job = email_login.reserve_login_email("one@ulb.be", "a")
    settings.EMAIL_LOGIN_ENABLED = False
    tasks.send_login_email(job.pk)
    assert not mailoutbox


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
