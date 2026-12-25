"""QR-code attendance for bootcamps.

Each attendance session has a session QR the lead projects. It carries only a join code,
which students use to join the session from the scanner, a link or by typing the code.
After joining, and after passing the session quiz when the lead made it mandatory, a
student gets a personal attendance pass for that one session (BootcampSessionPass). The
pass QR carries only an opaque token:

    token = base64url(HMAC-SHA256(attendance key, "sltc-bootcamp-session-pass:" + nonce))

The database stores the random nonce and the SHA-256 hash of the token, never the token
itself, so a database copy alone cannot be used to forge a pass. The pass names no
student, bootcamp or session; the server looks those up from the hash. Verifying a pass
(lead camera scan, lead upload or student upload) marks attendance once and uses up the
pass. The attendance key is settings.SLTC_ATTENDANCE_QR_KEY when set, otherwise SECRET_KEY.

BootcampAttendanceCredential is the earlier per-registration pass. Its table is kept so no
data is lost, but new passes are no longer issued from it.
"""

import base64
import hashlib
import hmac
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from .fields import JSONTextField
from .models import Bootcamp, BootcampRegistration

QR_PAYLOAD_PREFIX = "SLTCBC1:"
PASS_PAYLOAD_PREFIX = "SLTCAP1:"
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")
# No 0/O, 1/I/L, so a code read off a projector is typed correctly.
JOIN_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
JOIN_CODE_LENGTH = 8
# A pass for a session with no end time stays valid this long after it is issued.
PASS_FALLBACK_HOURS = 6


def _attendance_key():
    key = getattr(settings, "SLTC_ATTENDANCE_QR_KEY", "") or settings.SECRET_KEY
    return key.encode("utf-8")


def derive_token(nonce):
    digest = hmac.new(_attendance_key(), b"sltc-bootcamp-attendance:" + nonce.encode("ascii"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def hash_token(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def parse_qr_payload(raw):
    """Return the token from a scanned QR payload, or None when it is not an SLTC pass."""
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    if value.startswith(QR_PAYLOAD_PREFIX):
        value = value[len(QR_PAYLOAD_PREFIX):]
    return value if _TOKEN_PATTERN.match(value) else None


def derive_pass_token(nonce):
    digest = hmac.new(_attendance_key(), b"sltc-bootcamp-session-pass:" + nonce.encode("ascii"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def parse_pass_payload(raw):
    """Return the token from a scanned personal pass, or None when it is not one."""
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    if value.startswith(PASS_PAYLOAD_PREFIX):
        value = value[len(PASS_PAYLOAD_PREFIX):]
    return value if _TOKEN_PATTERN.match(value) else None


def new_join_code():
    return "".join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(JOIN_CODE_LENGTH))


def normalize_join_code(raw):
    """Accept a typed code, a scanned session QR or a join link; return the bare code."""
    if not isinstance(raw, str):
        return ""
    value = raw.strip()
    if "bootcamp_join=" in value:
        value = value.split("bootcamp_join=", 1)[1].split("&", 1)[0].split("#", 1)[0]
    value = value.upper().replace("-", "").replace(" ", "")
    if len(value) != JOIN_CODE_LENGTH or any(char not in JOIN_CODE_ALPHABET for char in value):
        return ""
    return value


class BootcampAttendanceSession(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    class QuizStatus(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        CLOSED = "closed", "Closed"

    bootcamp = models.ForeignKey(Bootcamp, on_delete=models.CASCADE, related_name="attendance_sessions")
    title = models.CharField(max_length=120)
    session_date = models.DateField()
    description = models.TextField(blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    # Session QR. Students can join while the session is open, joining is active and the
    # join window has not run out.
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    join_code = models.CharField(max_length=12, unique=True, null=True, blank=True)
    join_active = models.BooleanField(default=True)
    join_expires_at = models.DateTimeField(null=True, blank=True)
    qr_validity_minutes = models.PositiveSmallIntegerField(default=15)
    allow_student_upload = models.BooleanField(default=True)
    counts_for_certificate = models.BooleanField(default=True)

    # Session quiz. When required, a student's pass is issued only after passing it.
    quiz_required = models.BooleanField(default=False)
    quiz_status = models.CharField(max_length=10, choices=QuizStatus.choices, default=QuizStatus.DRAFT)
    quiz_duration_minutes = models.PositiveSmallIntegerField(default=10)
    quiz_question_count = models.PositiveSmallIntegerField(default=0)  # 0: every question
    quiz_pass_mark = models.PositiveSmallIntegerField(default=60)  # percent
    quiz_max_attempts = models.PositiveSmallIntegerField(default=1)
    quiz_opens_at = models.DateTimeField(null=True, blank=True)
    quiz_closes_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["session_date", "id"]

    def __str__(self):
        return "{} - {}".format(self.bootcamp.title, self.title)

    def accepting_joins(self, now=None):
        now = now or timezone.now()
        return (
            self.status == self.Status.OPEN and self.join_active and bool(self.join_code)
            and (self.join_expires_at is None or now <= self.join_expires_at)
        )

    def quiz_open(self, now=None):
        now = now or timezone.now()
        return (
            self.quiz_status == self.QuizStatus.PUBLISHED
            and (self.quiz_opens_at is None or now >= self.quiz_opens_at)
            and (self.quiz_closes_at is None or now <= self.quiz_closes_at)
        )


class BootcampAttendanceCredential(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        REVOKED = "revoked", "Revoked"

    registration = models.OneToOneField(
        BootcampRegistration, on_delete=models.CASCADE, related_name="attendance_credential"
    )
    nonce = models.CharField(max_length=64)
    token_hash = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def rotate(self):
        """Give the credential a fresh token; the previous QR code stops working."""
        self.nonce = secrets.token_hex(32)
        self.token_hash = hash_token(derive_token(self.nonce))

    @property
    def token(self):
        return derive_token(self.nonce)

    @property
    def qr_payload(self):
        return QR_PAYLOAD_PREFIX + self.token

    def matches_current_key(self):
        return hmac.compare_digest(hash_token(self.token), self.token_hash)

    @classmethod
    def issue_for(cls, registration):
        """Return the registration's credential, creating an active one if none exists.

        Never reactivates a revoked credential.
        """
        credential = cls.objects.filter(registration=registration).first()
        if credential:
            return credential
        credential = cls(registration=registration)
        credential.rotate()
        credential.save()
        return credential


class BootcampAttendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"

    class Method(models.TextChoices):
        CAMERA = "camera", "QR camera scan"
        UPLOAD = "upload", "QR image upload"
        STUDENT_UPLOAD = "student_upload", "Student pass upload"
        MANUAL = "manual", "Manual"

    session = models.ForeignKey(BootcampAttendanceSession, on_delete=models.CASCADE, related_name="records")
    registration = models.ForeignKey(
        BootcampRegistration, on_delete=models.CASCADE, related_name="attendance_records"
    )
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PRESENT)
    method = models.CharField(max_length=16, choices=Method.choices)
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    session_pass = models.ForeignKey(
        "BootcampSessionPass", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    reason = models.CharField(max_length=500, blank=True)
    marked_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["marked_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["session", "registration"], name="unique_bootcamp_session_attendance"),
        ]


class BootcampAttendanceLog(models.Model):
    """Append-only audit trail for attendance sessions, corrections and credentials."""

    bootcamp = models.ForeignKey(Bootcamp, on_delete=models.CASCADE, related_name="attendance_logs")
    session = models.ForeignKey(
        BootcampAttendanceSession, on_delete=models.SET_NULL, null=True, blank=True, related_name="logs"
    )
    registration = models.ForeignKey(
        BootcampRegistration, on_delete=models.SET_NULL, null=True, blank=True, related_name="attendance_logs"
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    action = models.CharField(max_length=40)
    details = JSONTextField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class BootcampQuizQuestion(models.Model):
    class Kind(models.TextChoices):
        MCQ = "mcq", "Multiple choice"
        TRUE_FALSE = "true_false", "True / False"
        SHORT_ANSWER = "short_answer", "Short answer"

    session = models.ForeignKey(BootcampAttendanceSession, on_delete=models.CASCADE, related_name="quiz_questions")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    text = models.TextField()
    options = JSONTextField(default=list, blank=True)
    # mcq: index of the right option; true_false: true or false; short_answer: accepted answers.
    correct_answer = JSONTextField(default=list, blank=True)
    points = models.PositiveSmallIntegerField(default=1)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]


class BootcampQuizAttempt(models.Model):
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "In progress"
        SUBMITTED = "submitted", "Submitted"
        EXPIRED = "expired", "Expired"

    session = models.ForeignKey(BootcampAttendanceSession, on_delete=models.CASCADE, related_name="quiz_attempts")
    registration = models.ForeignKey(BootcampRegistration, on_delete=models.CASCADE, related_name="quiz_attempts")
    attempt_number = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.IN_PROGRESS)
    question_ids = JSONTextField(default=list, blank=True)
    answers = JSONTextField(default=dict, blank=True)
    started_at = models.DateTimeField(default=timezone.now)
    deadline = models.DateTimeField()
    submitted_at = models.DateTimeField(null=True, blank=True)
    score = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    percentage = models.FloatField(default=0)
    passed = models.BooleanField(default=False)
    auto_submitted = models.BooleanField(default=False)

    class Meta:
        ordering = ["started_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "registration", "attempt_number"], name="unique_bootcamp_quiz_attempt"
            ),
        ]


class BootcampSessionPass(models.Model):
    """A student's place in one attendance session, and their single-use personal pass."""

    class Status(models.TextChoices):
        AWAITING_QUIZ = "awaiting_quiz", "Awaiting quiz"
        READY = "ready", "Ready to verify"
        USED = "used", "Attendance verified"
        REVOKED = "revoked", "Revoked"

    class JoinMethod(models.TextChoices):
        SCAN = "scan", "Scanned session QR"
        LINK = "link", "Session link"
        CODE = "code", "Typed session code"

    session = models.ForeignKey(BootcampAttendanceSession, on_delete=models.CASCADE, related_name="passes")
    registration = models.ForeignKey(BootcampRegistration, on_delete=models.CASCADE, related_name="session_passes")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.AWAITING_QUIZ)
    join_method = models.CharField(max_length=8, choices=JoinMethod.choices, default=JoinMethod.CODE)
    joined_at = models.DateTimeField(default=timezone.now)
    nonce = models.CharField(max_length=64, blank=True)
    token_hash = models.CharField(max_length=64, unique=True, null=True, blank=True)
    issued_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["joined_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["session", "registration"], name="unique_bootcamp_session_pass"),
        ]

    def issue(self, now=None):
        """Give the pass a fresh token; any earlier QR for it stops working."""
        now = now or timezone.now()
        self.nonce = secrets.token_hex(32)
        self.token_hash = hash_token(derive_pass_token(self.nonce))
        self.status = self.Status.READY
        self.issued_at = now
        session = self.session
        if session.ends_at and session.ends_at > now:
            self.expires_at = session.ends_at
        else:
            self.expires_at = now + timedelta(hours=PASS_FALLBACK_HOURS)

    @property
    def qr_payload(self):
        if self.status != self.Status.READY or not self.nonce:
            return None
        return PASS_PAYLOAD_PREFIX + derive_pass_token(self.nonce)
