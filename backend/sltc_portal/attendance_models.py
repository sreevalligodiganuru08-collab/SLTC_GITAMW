"""QR-code attendance for bootcamps.

A credential is issued per BootcampRegistration once the registration is approved.
The QR code carries only an opaque token:

    token = base64url(HMAC-SHA256(attendance key, credential.nonce))

The database stores the random nonce and the SHA-256 hash of the token, never the
token itself, so a database copy alone cannot be used to forge a pass. The pass can
still be re-rendered for the student by recomputing the token on the server.
The attendance key is settings.SLTC_ATTENDANCE_QR_KEY when set, otherwise SECRET_KEY.
"""

import base64
import hashlib
import hmac
import re
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

from .fields import JSONTextField
from .models import Bootcamp, BootcampRegistration

QR_PAYLOAD_PREFIX = "SLTCBC1:"
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")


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


class BootcampAttendanceSession(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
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

    class Meta:
        ordering = ["session_date", "id"]

    def __str__(self):
        return "{} - {}".format(self.bootcamp.title, self.title)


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
        MANUAL = "manual", "Manual"

    session = models.ForeignKey(BootcampAttendanceSession, on_delete=models.CASCADE, related_name="records")
    registration = models.ForeignKey(
        BootcampRegistration, on_delete=models.CASCADE, related_name="attendance_records"
    )
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PRESENT)
    method = models.CharField(max_length=8, choices=Method.choices)
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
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
