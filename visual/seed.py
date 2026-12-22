"""Demo data for the screenshot tour: a small, believable DocHub.

Everything is fixed (no random), so two runs give the same pages.
Dates are relative to "now", so "il y a 3 jours" reads the same on every run.
"""

import hashlib
import random
from dataclasses import dataclass
from datetime import timedelta
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.utils import timezone

from catalog.models import Course, CourseUserView
from documents.models import Document, Vote
from documents.thumbnail import get_thumbnail
from moderation.models import ModerationLog, RepresentativeRequest
from stats.models import DailyStat, Metric
from tags.models import Tag
from users.models import User

FILES = settings.BASE_DIR / "documents" / "tests" / "files"
CATALOG = settings.BASE_DIR / "catalog" / "ingest" / "seed"

# (title, tags, pages file). The first course gets all of them.
DOCUMENTS = [
    ("Synthèse complète du cours", ["synthese", "resume"], "3pages.pdf"),
    ("Examen janvier 2025", ["examen", "officiel"], "1page.pdf"),
    ("Examen août 2024 avec corrections", ["examen"], "3pages.pdf"),
    ("Notes de TP 1 à 5", ["notes"], "1page.pdf"),
    ("Syllabus officiel", ["syllabus", "officiel"], "3pages.pdf"),
    ("Formulaire pour l'examen", ["resume"], "1page.pdf"),
]


@dataclass
class Seed:
    """The objects the tour needs to build its URLs."""

    admin: User  # staff
    moderator: User
    student: User  # a regular, follows courses, has shared documents
    newcomer: User  # first login today
    applicant: User  # wants to become a moderator, request pending
    rejected: User  # asked to become a moderator, was refused
    course: Course  # full of documents
    empty_course: Course  # no document yet
    document: Document  # a done document, by `student`
    other_document: Document  # a done document, by someone else
    processing_document: Document
    error_document: Document  # its processing failed
    unconvertible_document: Document  # a .zip: no preview, only a download
    archived_course: Course  # from an older catalog year
    archived_document: Document


def _user(netid: str, first: str, last: str, **extra) -> User:
    return User.objects.create_user(
        netid=netid,
        first_name=first,
        last_name=last,
        email=f"{netid}@ulb.be",
        **extra,
    )


def _make_old(user: User, days: int) -> None:
    User.objects.filter(pk=user.pk).update(
        created=timezone.now() - timedelta(days=days)
    )


def _attach_pdf(document: Document, name: str, thumbnails: dict) -> None:
    """Give a document a real PDF and a real thumbnail, as the Celery tasks do."""
    with (FILES / name).open("rb") as fd:
        document.original.save(name, File(fd), save=False)
    document.pdf = document.original
    document.size = (FILES / name).stat().st_size
    # The real checksum, so sharing the same file again is caught as a duplicate.
    document.md5 = hashlib.md5((FILES / name).read_bytes()).hexdigest()
    if name not in thumbnails:
        with (FILES / name).open("rb") as fd:
            _, img = get_thumbnail(stream=fd)
        blob = BytesIO()
        img.save(blob, "webp", quality=20)
        thumbnails[name] = blob.getvalue()
    document.thumbnail.save(f"{Path(name).stem}.webp", ContentFile(thumbnails[name]))


def _seed_moderation(admin, moderator, applicant, rejected, hidden, renamed) -> None:
    """A promotion, a few edits, one pending and one refused request."""
    ModerationLog.track(
        user=admin, content_object=moderator, values={"is_moderator": (False, True)}
    )
    ModerationLog.track(
        user=moderator, content_object=hidden, values={"hidden": (False, True)}
    )
    ModerationLog.track(
        user=moderator,
        content_object=renamed,
        values={"name": ("exam janv", renamed.name)},
    )
    RepresentativeRequest.objects.create(
        user=applicant,
        faculty=RepresentativeRequest.Faculty.choices[0][0],
        role=RepresentativeRequest.Role.choices[0][0],
        comment="Je suis délégué de BA1 sciences.",
    )
    RepresentativeRequest.objects.create(
        user=rejected,
        faculty=RepresentativeRequest.Faculty.choices[0][0],
        role=RepresentativeRequest.Role.choices[0][0],
        processed=True,
        rejection_reason="Merci de préciser ton année et ton cursus.",
    )


def _seed_stats() -> None:
    """Two months of daily stats, so the stats page has curves to draw."""
    rng = random.Random(42)
    today = timezone.localdate()
    DailyStat.objects.bulk_create(
        DailyStat(
            date=today - timedelta(days=day),
            name=metric,
            value=rng.randint(20, 200) // (1 if day % 7 < 5 else 3),
        )
        for day in range(60)
        for metric in (
            Metric.DOCUMENT_VIEW,
            Metric.DOCUMENT_DOWNLOAD,
            Metric.COURSE_PAGE_VIEW,
            Metric.LOGIN_SUCCESS,
            Metric.SEARCH_QUERY,
        )
    )


def seed() -> Seed:
    # The catalog: two programs, a few courses, and an archived year.
    call_command(
        "sync_catalog", str(CATALOG / "seed_catalog_2024_2025.json"), apply=True
    )
    call_command(
        "sync_catalog", str(CATALOG / "seed_catalog_2025_2026.json"), apply=True
    )
    tags = {
        name: Tag.objects.get_or_create(name=name)[0]
        for name in ("syllabus", "officiel", "examen", "resume", "synthese", "notes")
    }

    admin = _user("gaston", "Gaston", "Lagaffe", is_staff=True)
    moderator = _user("prunelle", "Léon", "Prunelle", is_moderator=True)
    User.objects.filter(pk=moderator.pk).update(promoted_by=admin)
    student = _user("alice", "Alice", "Dupont")
    author = _user("bertrand", "Bertrand", "Labevue")
    newcomer = _user("newcomer", "Nina", "Nouvelle")
    applicant = _user("charlie", "Charlie", "Martin")
    rejected = _user("denis", "Denis", "Leroy")
    for user, days in ((admin, 900), (moderator, 400), (student, 200), (author, 300)):
        _make_old(user, days)
    for user, days in ((applicant, 60), (rejected, 90)):
        _make_old(user, days)

    courses = list(Course.objects.filter(is_archive=False).order_by("slug"))
    course = Course.objects.get(slug="math-s101")
    empty_course = Course.objects.get(slug="chim-s202")
    archived_course = Course.objects.get(slug="hist-s102")

    # Documents: the main course gets the full list, the others a few each.
    thumbnails: dict[str, bytes] = {}
    documents = []
    for index, (title, tag_names, pdf) in enumerate(DOCUMENTS):
        owner = student if index % 3 == 0 else author
        doc = Document(
            name=title,
            course=course,
            user=owner,
            description="Fait avec amour pendant le blocus." if index == 0 else "",
            state=Document.DocumentState.DONE,
            pages=3 if pdf == "3pages.pdf" else 1,
            views=120 - index * 17,
            downloads=40 - index * 6,
            file_type=".pdf",
            staff_pick=index == 0,
        )
        _attach_pdf(doc, pdf, thumbnails)
        doc.save()
        doc.tags.set([tags[name] for name in tag_names])
        documents.append(doc)
    for other in [*courses, archived_course]:
        if other in (course, empty_course):
            continue
        for title, tag_names, pdf in DOCUMENTS[1:3]:
            doc = Document(
                name=title,
                course=other,
                user=author,
                state=Document.DocumentState.DONE,
                pages=1,
                file_type=".pdf",
            )
            _attach_pdf(doc, pdf, thumbnails)
            doc.save()
            doc.tags.set([tags[name] for name in tag_names])

    processing = Document.objects.create(
        name="Résumé en cours d'envoi",
        course=course,
        user=student,
        state=Document.DocumentState.PROCESSING,
    )
    error = Document.objects.create(
        name="Scan des notes de labo",
        course=course,
        user=student,
        state=Document.DocumentState.ERROR,
    )
    unconvertible = Document(
        name="Sources LaTeX du résumé",
        course=course,
        user=author,
        state=Document.DocumentState.DONE,
        file_type=".zip",
    )
    unconvertible.original.save("sources.zip", ContentFile(b"PK\x05\x06" + bytes(18)))
    unconvertible.size = unconvertible.original.size
    unconvertible.save()
    hidden = Document.objects.create(
        name="Doublon du syllabus",
        course=course,
        user=author,
        state=Document.DocumentState.DONE,
        hidden=True,
    )

    # Likes, follows and visits.
    for doc, likers in zip(
        documents,
        # documents[1] is the one the tour likes as `student`: not liked yet.
        [[admin, moderator, author], [moderator, author], [student]],
        strict=False,
    ):
        for liker in likers:
            Vote.objects.create(
                user=liker, document=doc, vote_type=Vote.VoteType.UPVOTE
            )
    followed_courses = [
        course,
        *[c for c in courses if c not in (course, empty_course)][:2],
    ]
    for followed in followed_courses:
        followed.followed_by.add(student)
        CourseUserView.objects.create(user=student, course=followed, views=4)
    course.followed_by.add(moderator)

    _seed_moderation(admin, moderator, applicant, rejected, hidden, documents[1])
    _seed_stats()

    return Seed(
        admin=admin,
        moderator=User.objects.get(pk=moderator.pk),
        student=student,
        newcomer=newcomer,
        applicant=applicant,
        rejected=rejected,
        course=course,
        empty_course=empty_course,
        document=documents[0],
        other_document=documents[1],
        processing_document=processing,
        error_document=error,
        unconvertible_document=unconvertible,
        archived_course=archived_course,
        archived_document=Document.objects.get(
            course=archived_course, name=DOCUMENTS[1][0]
        ),
    )
