from celery import shared_task
from django.conf import settings

from users.email_login import deliver_login_email


@shared_task(ignore_result=True)
def send_login_email(pk: int) -> None:
    if not settings.CAS_ENABLED:
        deliver_login_email(pk)
