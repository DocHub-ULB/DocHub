from django.conf import settings

from users.forms import EmailLoginForm


def version(context):
    return {"GIT_DESCRIBE": getattr(settings, "GIT_DESCRIBE", None)}


def login_method(request):
    # Django instantiates the form only when a template uses it.
    return {
        "EMAIL_LOGIN_ENABLED": settings.EMAIL_LOGIN_ENABLED,
        "email_login_form": EmailLoginForm,
    }
