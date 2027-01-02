import uuid

from django.contrib.auth.hashers import check_password
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Office(models.Model):
    name = models.CharField(max_length=120, unique=True)
    active = models.BooleanField(default=True)
    # The assistant sends questions to a company outside, so an office has to agree first.
    chat_on = models.BooleanField(default=False)

    def __str__(self):
        return self.name

    def clean(self):
        self.name = " ".join(self.name.split())
        others = Office.objects.exclude(pk=self.pk).values_list("name", flat=True)
        if self.name.casefold() in (" ".join(name.split()).casefold() for name in others):
            text = "There is already an office with this name. Choose another one."
            raise ValidationError({"name": text})


class User(AbstractUser):
    ADMIN, OFFICER, STAFF, VIEWER = "admin", "officer", "staff", "viewer"
    # Administrators belong to no office. They manage logins and cannot open cases.
    ROLES = [(ADMIN, "Administrator")]
    OFFICE_ROLES = [
        (OFFICER, "Officer: create, edit and approve; see the history"),
        (STAFF, "Staff: create and edit calculations"),
        (VIEWER, "Viewer: read only"),
    ]
    ROLES += OFFICE_ROLES
    office = models.ForeignKey(Office, on_delete=models.PROTECT, null=True)
    role = models.CharField(max_length=10, choices=ROLES, default=VIEWER)
    must_change_password = models.BooleanField(default=True)
    # Wrong tries at the current password, on the page that changes it.
    wrong_passwords = models.PositiveSmallIntegerField(default=0, editable=False)
    # The words of the assistant's panel. Its answers follow the question.
    chat_language = models.CharField(
        max_length=2, choices=[("en", "English"), ("ta", "தமிழ்")], default="en"
    )

    class Meta(AbstractUser.Meta):
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role="admin", office__isnull=True)
                | (~models.Q(role="admin") & models.Q(office__isnull=False)),
                name="admin_or_office_member",
            )
        ]

    @classmethod
    def normalize_username(cls, username):
        """Names are stored, looked up and locked in this one form."""
        return super().normalize_username(username).strip().lower()

    def check_password(self, raw_password):
        """Like Django's, which also saves an old hash again in a newer, stronger form.

        Here that is only done while the old hash is still there. Otherwise signing in at
        the moment of a reset would bring the old password back.
        """
        before = self.password

        def stronger(raw):
            self.set_password(raw)
            self._password = None
            same = User.objects.filter(pk=self.pk, password=before)
            same.update(password=self.password)
            self.refresh_from_db(fields=["password"])

        good = check_password(raw_password, before, stronger)
        # What is saved now counts: it can be a new password.
        return good and (
            self.password == before or check_password(raw_password, self.password)
        )

    @property
    def is_admin(self):
        return self.role == self.ADMIN

    @property
    def is_officer(self):
        return self.role == self.OFFICER

    @property
    def can_edit(self):
        return self.role in (self.OFFICER, self.STAFF)

    @property
    def display_name(self):
        return self.get_full_name() or self.username


class LeaseCase(models.Model):
    DRAFT, APPROVED = "draft", "approved"
    STATUSES = [(DRAFT, "Draft"), (APPROVED, "Approved")]

    office = models.ForeignKey(Office, on_delete=models.PROTECT)
    number = models.CharField(max_length=20)
    document_ref = models.CharField("Document / TP number", max_length=60, blank=True)
    lessor = models.CharField(max_length=200)
    lessee = models.CharField(max_length=200)
    property_details = models.TextField(max_length=1000, blank=True)
    inputs = models.JSONField()
    # Stored, so a later change of rates never alters an earlier calculation.
    result = models.JSONField()
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT)
    version = models.PositiveIntegerField(default=1)
    # Made for each opened form, so that sending it twice adds no second calculation.
    form_key = models.UUIDField(null=True, unique=True, editable=False)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    approved_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["office", "number"], name="case_number_per_office"
            )
        ]


class WorkItem(models.Model):
    """One row of the sheet's work list. Deleted rows are kept, but not shown."""

    office = models.ForeignKey(Office, on_delete=models.PROTECT)
    key = models.UUIDField()  # chosen by the page, so a repeated save adds no copy
    data = models.JSONField()
    version = models.PositiveIntegerField(default=1)
    deleted = models.BooleanField(default=False)
    updated_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)
    # When the row was last written to the history.
    logged_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["office", "key"], name="work_item_key_per_office"
            )
        ]


class SheetItem(models.Model):
    """Something saved in the full sheet. See sheetstore.py for the areas."""

    DRAFT, APPROVED = LeaseCase.DRAFT, LeaseCase.APPROVED

    office = models.ForeignKey(Office, on_delete=models.PROTECT)
    # Set only for personal areas, such as a person's unfinished forms.
    owner = models.ForeignKey(User, on_delete=models.PROTECT, null=True, related_name="+")
    area = models.CharField(max_length=40)
    key = models.UUIDField()  # chosen by the page, so a repeated save adds no copy
    title = models.CharField(max_length=200, blank=True)
    data = models.JSONField()
    version = models.PositiveIntegerField(default=1)
    deleted = models.BooleanField(default=False)
    status = models.CharField(
        max_length=10, choices=LeaseCase.STATUSES, default=LeaseCase.DRAFT
    )
    approved_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True)
    updated_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)
    # The version in which the content last changed. Approving only raises `version`.
    content_version = models.PositiveIntegerField(default=1)
    # When editing was last written to the history. Empty after a reopening.
    logged_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        indexes = [models.Index(fields=["office", "area", "deleted"])]
        constraints = [
            models.UniqueConstraint(
                fields=["office", "key"], name="sheet_item_key_per_office"
            )
        ]

    @property
    def kind(self):
        from .sheetstore import LISTS, SHARED, TABS

        if self.area == "record":
            return TABS[self.data["tab"]]
        return LISTS.get(self.area) or SHARED.get(self.area, "")


class RateSchedule(models.Model):
    """Building rates for one period, entered by an administrator. See rates.py.

    A draft can be changed. Once published it is used for figures, so its rates stay as
    they are. A mistake is corrected by withdrawing it and publishing another. A discarded
    draft is kept as well: it is withdrawn without ever being published.
    """

    start = models.DateField()
    end = models.DateField()
    reference = models.CharField(max_length=200, blank=True)
    # {type: [rates of all classes, for each place]}, like inspection.BUILT_IN.
    rates = models.JSONField()
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    changed_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, related_name="+"
    )
    published_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, related_name="+"
    )
    published_at = models.DateTimeField(null=True)
    withdrawn_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, related_name="+"
    )
    withdrawn_at = models.DateTimeField(null=True)
    withdrawn_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["start", "id"]
        constraints = [
            # The same value for every draft, so there cannot be a second one.
            models.UniqueConstraint(
                models.Value(1),
                condition=models.Q(published_at__isnull=True, withdrawn_at__isnull=True),
                name="one_rate_draft",
            ),
            models.CheckConstraint(
                condition=models.Q(end__gte=models.F("start")),
                name="rates_end_after_start",
            ),
        ]

    def _refuse_unless_draft(self):
        """Looks at the saved row, not at what this object says."""
        kept = RateSchedule.objects.filter(pk=self.pk)
        if kept.exclude(published_at=None, withdrawn_at=None).exists():
            raise ValueError("Only a draft can be changed.")

    def save(self, *args, **kwargs):
        self._refuse_unless_draft()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        self._refuse_unless_draft()
        return super().delete(*args, **kwargs)

    def _end(self, user, reason, published):
        """The last change to a row. It is made once."""
        now = RateSchedule.objects.filter(
            pk=self.pk, published_at__isnull=not published, withdrawn_at=None
        )
        if not now.update(
            withdrawn_by=user, withdrawn_at=timezone.now(), withdrawn_reason=reason
        ):
            raise ValueError("These rates cannot be withdrawn or discarded now.")
        self.refresh_from_db()

    def withdraw(self, user, reason):
        self._end(user, reason, published=True)

    def discard(self, user):
        self._end(user, "Discarded as a draft", published=False)


class DataMark(models.Model):
    """One random value, which is changed when a backup is restored.

    The version numbers then start again at older ones, so an open page could take a
    colleague's new version for the one it knows. Every page sends back the mark it had.
    """

    value = models.UUIDField(default=uuid.uuid4)

    @classmethod
    def current(cls):
        return str(cls.objects.get_or_create(pk=1)[0].value)

    @classmethod
    def renew(cls):
        cls.objects.update_or_create(pk=1, defaults={"value": uuid.uuid4()})


class HistoryEntry(models.Model):
    """A record of who did what. The application only ever adds to it."""

    # Empty for what administrators do with their own login. They see it in the portal.
    office = models.ForeignKey(Office, on_delete=models.PROTECT, null=True)
    at = models.DateTimeField(auto_now_add=True)
    who = models.CharField(max_length=200)
    action = models.CharField(max_length=60)
    case = models.ForeignKey(LeaseCase, on_delete=models.PROTECT, null=True)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["-id"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError("History entries cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("History entries cannot be deleted.")


class ChatTalk(models.Model):
    """A chat with the assistant. Only its owner can read it. See offices/chat."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]


class ChatTurn(models.Model):
    """A question and what was answered. A question without an answer is not kept."""

    DONE, CUT_OFF, STOPPED = "done", "cut_off", "stopped"
    STATES = [(DONE, "Done"), (CUT_OFF, "Cut off"), (STOPPED, "Stopped")]

    talk = models.ForeignKey(ChatTalk, on_delete=models.CASCADE, related_name="turns")
    question = models.TextField()
    text = models.TextField()  # the answer as it was shown
    sources = models.JSONField(default=list)  # [{title, url}] under the answer
    found = models.JSONField(default=dict)  # {id: {title, url}} that it may name
    messages = models.JSONField()  # exactly what was exchanged with the service
    made_with = models.CharField(max_length=64)  # model and instructions, see answer.py
    state = models.CharField(max_length=10, choices=STATES)

    class Meta:
        ordering = ["id"]


class ChatUse(models.Model):
    """What one question used, without its words. It outlives the chat."""

    office = models.ForeignKey(Office, on_delete=models.PROTECT)
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True)
    ended = models.CharField(max_length=20, blank=True)  # done, or a word of words.py
    # The most it can cost while it runs, and then what it did cost.
    cost = models.DecimalField(max_digits=12, decimal_places=6)
    estimated = models.BooleanField(default=False)
    requests = models.PositiveSmallIntegerField(default=0)
    searches = models.PositiveSmallIntegerField(default=0)
    tokens_fresh = models.PositiveIntegerField(default=0)
    tokens_cached = models.PositiveIntegerField(default=0)
    tokens_kept = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["office", "at"], name="chat_use_office"),
            models.Index(fields=["user", "at"], name="chat_use_user"),
        ]


def record(user, action, case=None, detail="", office=None):
    HistoryEntry.objects.create(
        office=office or user.office,
        who=f"{user.display_name} ({user.username})",
        action=action,
        case=case,
        detail=detail,
    )
