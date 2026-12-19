from datetime import timedelta

from django.contrib.auth.models import AbstractBaseUser, UserManager
from django.db import models
from django.utils import timezone

# The email login (users/email_login.py) creates users before we know their
# netid. They get "email:<their address>" as netid. On their first CAS login,
# UlbCasBackend finds them by email and replaces it with the real netid.
PLACEHOLDER_NETID_PREFIX = "email:"


class CustomUserManager(UserManager):
    def _create_user(self, netid, email, password, **extra_fields):
        """
        Creates and saves a User with the given username, email and password.
        """
        now = timezone.now()
        if not netid:
            raise ValueError("The given netid must be set")
        email = self.normalize_email(email)
        user = self.model(netid=netid, email=email, last_login=now, **extra_fields)

        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, netid, email=None, password=None, **extra_fields):
        return self._create_user(netid, email, password, **extra_fields)

    def create_superuser(self, netid, email, password, **extra_fields):
        return self._create_user(netid, email, password, is_staff=True, **extra_fields)


class User(AbstractBaseUser):
    USERNAME_FIELD = "netid"
    REQUIRED_FIELDS = ["email", "first_name", "last_name"]
    objects = CustomUserManager()

    netid = models.CharField(max_length=512, unique=True)
    created = models.DateTimeField(auto_now_add=True)
    edited = models.DateTimeField(auto_now=True)
    first_name = models.CharField(max_length=512)
    last_name = models.CharField(max_length=512)
    email = models.CharField(max_length=512, unique=True)
    comment = models.TextField(blank=True, default="")

    is_staff = models.BooleanField(default=False)
    is_moderator = models.BooleanField(default=False)
    moderator_welcome_dismissed = models.BooleanField(default=False)
    promoted_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="promoted_users",
    )

    @property
    def is_recent(self):
        return timezone.now() - self.created < timedelta(days=30)

    @property
    def is_first_week(self):
        return timezone.now() - self.created < timedelta(days=7)

    @property
    def name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def following_courses(self):
        return self.courses_set.all()

    def has_module_perms(self, *args, **kwargs):
        return True  # TODO : is this a good idea ?

    def has_perm(self, perm_list, obj=None):
        return self.is_staff

    def moderation_perm(self, obj):
        return self.is_staff or self.is_moderator

    def write_perm(self, obj):
        # An anonymous document has no user, so only moderators can edit it.
        if obj and (obj.user_id == self.id):
            return True

        return self.moderation_perm(obj)

    def fullname(self):
        return self.name

    def get_short_name(self):
        return self.netid

    def initials(self):
        # A user created by the email login can have an empty last name.
        return self.first_name[:1] + self.last_name[:1]

    @property
    def has_placeholder_netid(self):
        """True for a user created by the email login, before their first CAS login."""
        return self.netid.startswith(PLACEHOLDER_NETID_PREFIX)


class CasFailure(models.Model):
    created = models.DateTimeField(auto_now_add=True)
    code = models.CharField(max_length=64)
    details = models.TextField(blank=True, default="")
    ticket = models.CharField(max_length=512, blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.code} ({self.created:%Y-%m-%d %H:%M})"


class LoginCode(models.Model):
    """A one-time login link and code, sent by email (see users/email_login.py).

    We only keep hashes of the link token and of the code, so a copy of the
    database does not let somebody log in.
    """

    created = models.DateTimeField(auto_now_add=True, db_index=True)
    email = models.CharField(max_length=512, db_index=True)
    source_hash = models.CharField(max_length=64, db_index=True, default="")
    delivery_failed = models.BooleanField(default=False)
    # The worker fills both hashes when it claims a pending delivery.
    token_hash = models.CharField(max_length=128, unique=True, null=True)
    code_hash = models.CharField(max_length=128)
    next_url = models.CharField(max_length=2048, blank=True, default="")
    attempts = models.PositiveSmallIntegerField(default=0)
    used = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.email} ({self.created:%Y-%m-%d %H:%M})"
