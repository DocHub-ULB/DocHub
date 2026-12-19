"""Log in with a link or a code sent to a ULB email address.

We use this when ULB's CAS is down (settings.CAS_ENABLED = False).

1. The student types their ULB address. We send one email with a link and
   a 6-digit code (send_login_email).
2. They either click the link (works in any browser) or type the code in the
   page that is still open (works if they read their email on their phone).
3. We find their account by email, or make a new one (get_or_create_user).

The link and the code are valid for VALIDITY, and only once. A code can be
tried MAX_ATTEMPTS times, so it is not possible to guess it.
"""

import logging
import secrets
from datetime import timedelta
from smtplib import SMTPException

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import F, Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from furl import furl

from users.models import PLACEHOLDER_NETID_PREFIX, LoginCode, User

logger = logging.getLogger(__name__)

# We accept addresses in both ULB domains. We do not take them as the same
# mailbox: ULB sometimes gives the same name to two people, one in each domain.
ULB_DOMAINS = ("ulb.be", "ulb.ac.be")

VALIDITY = timedelta(minutes=15)
MAX_ATTEMPTS = 5

# Limits on how many emails we send, so nobody can use us to flood a mailbox
# or get our SMTP server blocked.
MAX_EMAILS_PER_ADDRESS_PER_HOUR = 5
MAX_EMAILS_PER_HOUR = 1000

# We delete old login codes after this time.
KEEP_CODES_FOR = timedelta(days=1)


class TooManyEmails(Exception):
    pass


class EmailNotSent(Exception):
    pass


def normalize_email(email: str) -> str:
    """Lowercase, and remove the "+anything" of "name+anything@ulb.be".

    "name+anything@ulb.be" is the same mailbox as "name@ulb.be": without this,
    the same person could get a second account.
    """
    local, at, domain = email.strip().lower().rpartition("@")
    if not at:
        return domain
    return f"{local.split('+', 1)[0]}@{domain}"


def is_ulb_email(email: str) -> bool:
    """For an email that normalize_email() already changed."""
    local, _, domain = email.rpartition("@")
    return bool(local) and domain in ULB_DOMAINS


def find_user_by_email(email: str) -> User | None:
    """Find a user by email, only in the same domain.

    "name@ulb.be" does not find "name@ulb.ac.be": they can be two different
    people. Some old accounts have the same email with a different case: we
    take the oldest, so that the result is always the same.
    """
    return User.objects.filter(email__iexact=email).order_by("pk").first()


def guess_name(email: str) -> tuple[str, str]:
    """Guess the name from "firstname.lastname@ulb.be". The student can change it."""
    local = email.rpartition("@")[0]
    parts = [part for part in local.split(".") if part.isalpha()]
    if len(parts) < 2:
        return local, ""
    return parts[0].title(), " ".join(parts[1:]).title()


def get_or_create_user(email: str) -> tuple[User, bool]:
    user = find_user_by_email(email)
    if user is not None:
        return user, False

    first_name, last_name = guess_name(email)
    user = User.objects.create_user(
        netid=PLACEHOLDER_NETID_PREFIX + email,
        email=email,
        first_name=first_name,
        last_name=last_name,
    )
    return user, True


def _hash(value: str) -> str:
    return salted_hmac("users.email_login", value, algorithm="sha256").hexdigest()


def _still_valid() -> Q:
    return Q(used=False, created__gte=timezone.now() - VALIDITY)


def send_login_email(email: str, next_url: str = "") -> LoginCode:
    """Make a new login code for `email`, and send it by email.

    Raise TooManyEmails if we sent too many emails recently, and EmailNotSent
    if the SMTP server refused the email.
    """
    now = timezone.now()
    LoginCode.objects.filter(created__lt=now - KEEP_CODES_FOR).delete()

    last_hour = LoginCode.objects.filter(created__gte=now - timedelta(hours=1))
    if (
        last_hour.filter(email=email).count() >= MAX_EMAILS_PER_ADDRESS_PER_HOUR
        or last_hour.count() >= MAX_EMAILS_PER_HOUR
    ):
        raise TooManyEmails

    token = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1_000_000):06d}"
    login_code = LoginCode.objects.create(
        email=email,
        token_hash=_hash(token),
        code_hash=_hash(code),
        next_url=next_url,
    )

    link = furl(settings.BASE_URL)
    link.path = reverse("email_login_link", args=[token])
    context = {"code": code, "link": link.url, "validity_minutes": 15}
    try:
        send_mail(
            subject=f"Ton code de connexion DocHub : {code}",
            message=render_to_string("users/email_login/email.txt", context),
            from_email=None,  # settings.DEFAULT_FROM_EMAIL
            recipient_list=[email],
        )
    except (SMTPException, OSError) as e:
        logger.exception("Could not send the login email")
        login_code.delete()
        raise EmailNotSent from e

    return login_code


def find_by_token(token: str) -> LoginCode | None:
    """The login code for a link, if it is still valid. Does not use it."""
    return LoginCode.objects.filter(_still_valid(), token_hash=_hash(token)).first()


def use_token(token: str) -> LoginCode | None:
    """Use the login code for a link. Return it, or None if it is not valid."""
    login_code = find_by_token(token)
    if login_code is None or not _mark_used(login_code):
        return None
    return login_code


def use_code(login_code: LoginCode, code: str) -> bool:
    """Check a code that the student typed. Return True if it is correct.

    We count the attempt before we compare, in one database query, so two
    requests at the same time cannot try more than MAX_ATTEMPTS codes.
    """
    counted = LoginCode.objects.filter(
        _still_valid(), pk=login_code.pk, attempts__lt=MAX_ATTEMPTS
    ).update(attempts=F("attempts") + 1)
    if not counted:
        return False

    if not constant_time_compare(_hash(code.strip()), login_code.code_hash):
        return False
    return _mark_used(login_code)


def attempts_left(login_code: LoginCode) -> int:
    """How many codes the student can still try. 0 if the code cannot work anymore."""
    login_code.refresh_from_db()
    if login_code.used or login_code.created < timezone.now() - VALIDITY:
        return 0
    return max(0, MAX_ATTEMPTS - login_code.attempts)


def _mark_used(login_code: LoginCode) -> bool:
    # Only one request can change "used" from False to True.
    return bool(
        LoginCode.objects.filter(_still_valid(), pk=login_code.pk).update(used=True)
    )
