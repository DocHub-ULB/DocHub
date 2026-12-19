from django.conf import settings


def version(context):
    return {"GIT_DESCRIBE": getattr(settings, "GIT_DESCRIBE", None)}


def login_method(context):
    """Tell the templates if the login button goes to CAS or to the email login."""
    return {"CAS_ENABLED": settings.CAS_ENABLED}
