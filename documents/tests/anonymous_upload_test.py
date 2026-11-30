from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from catalog.models import Course
from documents.models import Document
from users.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def local_storage(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.STORAGES = {
        **settings.STORAGES,
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    }


@pytest.fixture
def course():
    return Course.objects.create(name="Test Course", slug="info-f101")


@pytest.fixture
def anonymous_document(course):
    return Document.objects.create(
        name="Notes anonymes",
        user=None,
        course=course,
        state=Document.DocumentState.DONE,
    )


def upload(client, course, **data):
    with patch("documents.models.process_document.delay"):
        return client.post(
            reverse("document_put", args=[course.slug]),
            {"file": SimpleUploadedFile("notes.pdf", b"Some notes"), **data},
        )


def test_anonymous_upload_keeps_no_user(client, user, course):
    client.force_login(user)
    response = upload(client, course, name="Notes", anonymous="on")
    assert response.status_code == 302
    assert Document.objects.get(course=course).user is None


def test_upload_keeps_the_user_by_default(client, user, course):
    client.force_login(user)
    upload(client, course, name="Notes")
    assert Document.objects.get(course=course).user == user


def test_upload_form_has_the_anonymous_checkbox(client, user, course):
    client.force_login(user)
    response = client.get(reverse("document_put", args=[course.slug]))
    assert 'name="anonymous"' in response.content.decode()


def test_pages_show_anonymous_documents(client, user, course, anonymous_document):
    client.force_login(user)
    pages = [
        reverse("catalog:course_show", args=[course.slug]),
        reverse("document_show", args=[anonymous_document.pk]),
    ]
    for page in pages:
        response = client.get(page)
        assert response.status_code == 200
        assert "Théodore Verhaegen" in response.content.decode()


def test_only_moderators_can_edit_anonymous_documents(client, user, anonymous_document):
    client.force_login(user)
    response = client.get(reverse("document_edit", args=[anonymous_document.pk]))
    assert response.status_code == 403
    # The styled error page, in French, not a raw line of text.
    assert "Tu ne peux pas modifier ce document." in response.content.decode()
    assert "Erreur 403" in response.content.decode()

    moderator = User.objects.create_user(
        netid="moderator",
        email="moderator@example.com",
        first_name="Mod",
        last_name="Erator",
        is_moderator=True,
    )
    client.force_login(moderator)
    response = client.get(reverse("document_edit", args=[anonymous_document.pk]))
    assert response.status_code == 200
