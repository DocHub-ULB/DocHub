import logging
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.contrib.auth import authenticate, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods, require_POST
from kombu.exceptions import OperationalError
from requests.exceptions import ConnectionError, SSLError

from users import email_login, tasks
from users.authBackend import (
    CasInvalidService,
    CasInvalidTicket,
    CasParseError,
    CasRejectError,
    CasRequestError,
    UlbCasBackend,
)
from users.forms import EmailLoginForm, LoginCodeForm, NameForm
from users.models import CasFailure, LoginCode

# The login code that the student asked for in this browser, so that the
# code page knows which code to check.
SESSION_LOGIN_CODE_ID = "email_login_code_id"

logger = logging.getLogger(__name__)


@login_required
@require_POST
def moderator_banner_hide(request):
    request.user.moderator_welcome_dismissed = True
    request.user.save(update_fields=["moderator_welcome_dismissed"])

    return HttpResponseRedirect(reverse("index"))


def login_view(request):
    """The login button: CAS, or the email login form when CAS is off."""
    if not settings.CAS_ENABLED:
        # The home page has the email login form.
        return _home_with_next(request.GET.get("next"))
    return cas_login_view(request)


def cas_login_view(request):
    """Go to CAS, even when CAS_ENABLED is off: the CAS login always stays
    available, for example to check if CAS works again."""
    next = request.GET.get("next")
    return_url = UlbCasBackend.get_login_url()
    resp = HttpResponseRedirect(return_url)
    if next:
        resp.set_cookie("next_url", next, max_age=10 * 60)  # 10 minutes
    return resp


def auth_ulb(request):
    ticket = request.GET.get("ticket", False)

    if not ticket:
        return TemplateResponse(
            request, "users/auth/no-ticket.html", {"args": request.GET}
        )

    try:
        user = authenticate(ticket=ticket)
    except (CasInvalidService, CasInvalidTicket) as e:
        already_retried = request.COOKIES.get("cas_autoretry") == "1"
        if already_retried:
            # Show an error page to the user
            logger.exception("CAS rejected after recovery attempt")
            _log_cas_failure(request, ticket, e.code, e.debug)
            return TemplateResponse(
                request, "users/auth/error.html", {"code": e.code, "debug": e.debug}
            )
        else:
            # If it's the first try, just redirect the user to the login page
            # so they get an automatic retry.
            # Also set a 60s cookie to avoid a second (or more) retry and an infinite redirect loop
            _log_cas_failure(request, ticket, f"AUTORETRY__{e.code}", e.debug)
            # cas_login, not login: the retry must go to CAS even when CAS_ENABLED is off.
            resp = HttpResponseRedirect(reverse("cas_login"))
            resp.set_cookie("cas_autoretry", "1", max_age=60)
            return resp
    except CasRejectError as e:
        logger.exception("CAS rejected")
        _log_cas_failure(request, ticket, e.code, e.debug)
        return TemplateResponse(
            request, "users/auth/error.html", {"code": e.code, "debug": e.debug}
        )
    except CasRequestError as e:
        logger.exception("CAS request error")
        cas_request = e.args[0]
        code = f"REQUEST_{cas_request.status_code}"
        debug = f"{cas_request.url}\n{cas_request.text[:1000]}"
        _log_cas_failure(request, ticket, code, debug)
        return TemplateResponse(
            request, "users/auth/error.html", {"code": code, "debug": debug}
        )
    except CasParseError as e:
        logger.exception("CAS parse error")
        _log_cas_failure(request, ticket, e.code, e.debug)
        return TemplateResponse(
            request, "users/auth/error.html", {"code": e.code, "debug": e.debug}
        )
    except (ConnectionError, SSLError) as e:
        logger.exception("CAS SSL error")
        code = "SSL"
        debug = str(e.args[0])
        _log_cas_failure(request, ticket, code, debug)
        return TemplateResponse(
            request, "users/auth/error.html", {"code": code, "debug": debug}
        )
    except Exception as e:
        logger.exception("CAS unknown error")
        code = "UNKNOWN"
        debug = str(e)
        _log_cas_failure(request, ticket, code, debug)
        return TemplateResponse(
            request, "users/auth/error.html", {"code": code, "debug": debug}
        )

    if user is None:
        _log_cas_failure(request, ticket, "AUTH_RETURNED_NONE", "")
        return TemplateResponse(request, "users/auth/unknown-error.html", {})

    login(request, user)

    next_url = request.COOKIES.get("next_url")

    if next_url and next_url.startswith("/"):
        resp = HttpResponseRedirect(next_url)
        # remove cookie with negative expiration date
        resp.set_cookie("next_url", "", max_age=-100000)
        return resp
    return HttpResponseRedirect("/")


def _log_cas_failure(request, ticket, code, details):
    CasFailure.objects.create(
        code=code,
        details=details,
        ticket=ticket or "",
        ip_address=request.META.get("REMOTE_ADDR"),
    )


# Email login: see users/email_login.py for how it works.


def _safe_next_url(request, next_url: str | None) -> str:
    """`next_url` if it goes to a page of DocHub, else an empty string."""
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return ""


def _next_query(next_url: str | None) -> dict[str, str]:
    """For reverse(query=...): ?next=... only if there is a next page."""
    return {"next": next_url} if next_url else {}


def _home_with_next(next_url: str | None) -> HttpResponseRedirect:
    return HttpResponseRedirect(reverse("index", query=_next_query(next_url)))


def only_without_cas(view):
    """The email login works only when CAS is off: then there is only one way
    to log in at a time. With CAS on, its pages go to the CAS login."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if settings.CAS_ENABLED:
            return redirect("login")
        return view(request, *args, **kwargs)

    return wrapper


@only_without_cas
def email_login_view(request):
    """Receive the email login form of the home page and of the login walls.

    This page only shows when the student must correct something: the form
    itself is on the home page (www/templates/_login_cta.html).
    """
    if request.method != "POST":
        return _home_with_next(request.GET.get("next"))

    next_url = _safe_next_url(request, request.POST.get("next"))
    form = EmailLoginForm(request.POST)
    if form.is_valid():
        try:
            login_code = email_login.reserve_login_email(
                form.cleaned_data["email"], email_login.source_hash(request), next_url
            )
        except email_login.ResendTooSoon:
            form.add_error(None, "Attends une minute avant de demander un autre email.")
        except email_login.TooManyEmails:
            form.add_error(
                None,
                "Trop de demandes. Si tu as reçu plusieurs emails, utilise le dernier "
                "ou réessaie plus tard.",
            )
        else:
            try:
                tasks.send_login_email.apply_async(
                    args=[login_code.pk],
                    retry=False,
                    expires=email_login.VALIDITY.total_seconds(),
                )
            except OperationalError:
                logger.exception("Could not queue login email")
                LoginCode.objects.filter(pk=login_code.pk).update(delivery_failed=True)
            request.session[SESSION_LOGIN_CODE_ID] = login_code.pk
            return redirect("email_login_code")

    return TemplateResponse(
        request,
        "users/email_login/request.html",
        {"form": form, "next": next_url},
    )


@only_without_cas
def email_login_code_view(request):
    login_code = LoginCode.objects.filter(
        pk=request.session.get(SESSION_LOGIN_CODE_ID)
    ).first()
    if login_code is None:
        return redirect("index")

    form = LoginCodeForm(request.POST or None)
    attempts_left = email_login.attempts_left(login_code)
    if request.method == "POST" and not login_code.token_hash:
        form.add_error(
            None, "Ton email est encore en cours d'envoi. Réessaie dans un instant."
        )
    elif request.method == "POST" and form.is_valid():
        if email_login.use_code(login_code, form.cleaned_data["code"]):
            return _finish_email_login(request, login_code)
        login_code.refresh_from_db()
        attempts_left = email_login.attempts_left(login_code)
        if attempts_left == 1:
            form.add_error("code", "Ce code n'est pas bon. Il te reste un essai.")
        elif attempts_left:
            form.add_error(
                "code", f"Ce code n'est pas bon. Il te reste {attempts_left} essais."
            )

    return TemplateResponse(
        request,
        "users/email_login/code.html",
        {
            "form": form,
            "email": login_code.email,
            "delivery_failed": login_code.delivery_failed,
            # The code has expired, was used, or had too many wrong tries.
            "code_is_dead": attempts_left == 0,
        },
    )


@never_cache
@sensitive_post_parameters("token")
@sensitive_variables("token")
@require_http_methods(["GET", "HEAD", "POST"])
def email_login_link_view(request):
    if settings.CAS_ENABLED:
        # An explicit fragment prevents browsers carrying the secret to CAS.
        return HttpResponseRedirect(reverse("login") + "#cas")
    if request.method != "POST":
        return TemplateResponse(request, "users/email_login/open.html")

    # Mail scanners may run JavaScript. Only the explicit confirmation
    # consumes the token, never the automatic preview.
    token = request.POST.get("token", "")
    confirm = request.POST.get("confirm") == "yes"
    login_code = (
        email_login.use_token(token) if confirm else email_login.find_by_token(token)
    )
    if login_code is None:
        return TemplateResponse(
            request, "users/email_login/expired.html", {}, status=410
        )
    if confirm:
        return _finish_email_login(request, login_code)

    return TemplateResponse(
        request,
        "users/email_login/link.html",
        {"email": login_code.email, "token": token},
    )


def _finish_email_login(request, login_code: LoginCode):
    user, created = email_login.get_or_create_user(login_code.email)
    request.session.pop(SESSION_LOGIN_CODE_ID, None)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")

    next_url = _safe_next_url(request, login_code.next_url) or "/"
    if created:
        return redirect(reverse("email_login_name", query=_next_query(next_url)))
    return HttpResponseRedirect(next_url)


@only_without_cas
@login_required
def email_login_name_view(request):
    """Allow name corrections during the first 24 hours after account creation."""
    if timezone.now() >= request.user.created + timedelta(hours=24):
        raise PermissionDenied

    next_url = _safe_next_url(
        request, request.POST.get("next") or request.GET.get("next")
    )
    form = NameForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        return HttpResponseRedirect(next_url or "/")

    return TemplateResponse(
        request,
        "users/email_login/name.html",
        {"form": form, "next": next_url},
    )
