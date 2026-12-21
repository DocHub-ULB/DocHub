"""One-time codes for existing DocHub accounts during a CAS outage."""

import logging
import secrets
from datetime import timedelta
from ipaddress import IPv6Address, ip_address, ip_network
from smtplib import SMTPException

from django.core.mail import send_mail
from django.db import connection, transaction
from django.db.models import F, Q
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from users.models import LoginCode

logger = logging.getLogger(__name__)

# We accept addresses in both ULB domains. We do not take them as the same
# mailbox: ULB sometimes gives the same name to two people, one in each domain.
ULB_DOMAINS = ("ulb.be", "ulb.ac.be")

VALIDITY = timedelta(minutes=15)
MAX_ATTEMPTS = 5

# Limits on how many emails we send, so nobody can use us to flood a mailbox
# or get our SMTP server blocked.
MAX_EMAILS_PER_ADDRESS_PER_HOUR = 5
RESEND_DELAY = timedelta(minutes=1)
MAX_EMAILS_PER_IP_PER_HOUR = 60
MAX_EMAILS_PER_HOUR = 1000

# We delete old login codes after this time.
KEEP_CODES_FOR = timedelta(days=1)


class TooManyEmails(Exception):
    pass


class ResendTooSoon(TooManyEmails):
    pass


def normalize_email(email: str) -> str:
    """Lowercase and strip plus tags so aliases share a quota."""
    local, at, domain = email.strip().lower().rpartition("@")
    if not at:
        return domain
    return f"{local.split('+', 1)[0]}@{domain}"


def is_ulb_email(email: str) -> bool:
    """For an email that normalize_email() already changed."""
    local, _, domain = email.rpartition("@")
    return bool(local) and domain in ULB_DOMAINS


def _hash(value: str) -> str:
    return salted_hmac("users.email_login", value, algorithm="sha256").hexdigest()


def _still_valid() -> Q:
    return Q(used=False, delivery_failed=False, created__gte=timezone.now() - VALIDITY)


def source_hash(request) -> str:
    # Production Caddy overwrites X-Forwarded-For and connects to Gunicorn
    # over a Unix socket (empty REMOTE_ADDR). Never trust it on TCP.
    peer = request.META.get("REMOTE_ADDR")
    if peer == "":
        peer = request.headers.get("x-forwarded-for", "")
    try:
        address = ip_address(peer)
    except ValueError:
        # Missing or malformed addresses share one quota.
        source = "unknown"
    else:
        if isinstance(address, IPv6Address):
            # Group privacy addresses from the same /64.
            source = str(address.ipv4_mapped or ip_network((address, 64), strict=False))
        else:
            source = str(address)
    return salted_hmac("users.login_source", source, algorithm="sha256").hexdigest()


@transaction.atomic
def reserve_login_email(email: str, source: str, next_url: str = "") -> LoginCode:
    """Reserve capacity before queueing. Failed deliveries still count."""
    # Serialize the short check-and-insert across all web workers, including
    # when there are no existing rows. SQLite takes a write lock on DELETE.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtext('users.login_email'))"
            )

    now = timezone.now()
    LoginCode.objects.filter(created__lt=now - KEEP_CODES_FOR).delete()
    last_hour = LoginCode.objects.filter(created__gte=now - timedelta(hours=1))
    # Plus tags and case share a quota. The two domains can belong to
    # different students, so keep the full normalized address.
    email = normalize_email(email)
    mailbox = last_hour.filter(email=email)
    if (
        last_hour.filter(source_hash=source).count() >= MAX_EMAILS_PER_IP_PER_HOUR
        or mailbox.count() >= MAX_EMAILS_PER_ADDRESS_PER_HOUR
        or last_hour.count() >= MAX_EMAILS_PER_HOUR
    ):
        raise TooManyEmails
    if mailbox.filter(created__gt=now - RESEND_DELAY).exists():
        raise ResendTooSoon
    return LoginCode.objects.create(email=email, source_hash=source, next_url=next_url)


def deliver_login_email(pk: int) -> None:
    # Only the row ID travels through the broker. Claim it once even if
    # Celery delivers the task twice.
    code = f"{secrets.randbelow(1_000_000):06d}"
    pending = LoginCode.objects.filter(_still_valid(), pk=pk, code_hash="")
    if not pending.update(code_hash=_hash(code)):
        return
    email = LoginCode.objects.get(pk=pk).email
    context = {"code": code, "validity_minutes": VALIDITY // timedelta(minutes=1)}
    try:
        sent = send_mail(
            subject=f"Ton code de connexion DocHub : {code}",
            message=render_to_string("users/email_login/email.txt", context),
            from_email=None,  # settings.DEFAULT_FROM_EMAIL
            recipient_list=[email],
        )
    except (SMTPException, OSError):
        logger.exception("Could not send the login email")
        sent = 0
    if not sent:
        LoginCode.objects.filter(pk=pk).update(delivery_failed=True)


def use_code(login_code: LoginCode, code: str) -> bool:
    """Check a code that the student typed. Return True if it is correct.

    We count the attempt before we compare, in one database query, so two
    requests at the same time cannot try more than MAX_ATTEMPTS codes.
    """
    if not login_code.code_hash:
        return False
    counted = LoginCode.objects.filter(
        _still_valid(),
        pk=login_code.pk,
        attempts__lt=MAX_ATTEMPTS,
    ).update(attempts=F("attempts") + 1)
    if not counted:
        return False

    if not constant_time_compare(_hash(code.strip()), login_code.code_hash):
        return False
    # Only one request can change "used" from False to True.
    return bool(
        LoginCode.objects.filter(_still_valid(), pk=login_code.pk).update(used=True)
    )


def attempts_left(login_code: LoginCode) -> int:
    """How many codes the student can still try. 0 if the code cannot work anymore."""
    if (
        login_code.used
        or login_code.delivery_failed
        or login_code.created < timezone.now() - VALIDITY
    ):
        return 0
    return max(0, MAX_ATTEMPTS - login_code.attempts)
