import re

import pytest
from django.urls import reverse

from users.models import User

pytestmark = pytest.mark.django_db


def page_title(response) -> str:
    match = re.search(r"<title>(.*?)</title>", response.content.decode(), re.DOTALL)
    assert match, "The page has no <title>"
    return " ".join(match.group(1).split())


def test_the_base_template_adds_the_suffix(client):
    client.force_login(
        User.objects.create_user(netid="someone", first_name="Some", last_name="One")
    )
    response = client.get(reverse("rgpd"))
    assert page_title(response) == "Tes données — DocHub"


def test_the_public_base_template_adds_the_suffix(client):
    response = client.get("/this-page-does-not-exist/")
    assert response.status_code == 404
    assert page_title(response) == "Erreur 404 — DocHub"
