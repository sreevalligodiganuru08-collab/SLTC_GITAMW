"""API for QR-code bootcamp attendance. See attendance_models.py for the QR design.

Who may do what:
- The lead who created a bootcamp, or a staff/superuser account, manages its attendance
  sessions and quizzes, verifies passes, corrects records, exports CSV and reviews
  certificate eligibility. Other leads are refused.
- A student with an approved registration joins that bootcamp's sessions, takes the
  session quiz, and sees and verifies only their own pass.
Every check is made here on the server; the frontend only mirrors them.
"""

import csv
import random
from collections import defaultdict
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from .attendance_models import (
    BootcampAttendance,
    BootcampAttendanceLog,
    BootcampAttendanceSession,
    BootcampQuizAttempt,
    BootcampQuizQuestion,
    BootcampSessionPass,
    hash_token,
    new_join_code,
    normalize_join_code,
    parse_pass_payload,
)
from .models import Bootcamp, BootcampRegistration, Certificate, User

VERIFY_MESSAGES = {
    "marked": "Attendance verified and marked.",
    "already_marked": "Attendance is already marked for this session.",
    "invalid": "This is not a valid attendance pass.",
    "wrong_bootcamp": "This pass belongs to another bootcamp.",
    "wrong_session": "This pass belongs to a different session of this bootcamp.",
    "wrong_student": "This pass belongs to another student.",
    "expired": "This pass has expired.",
    "incomplete": "The session quiz has not been passed yet, so this pass cannot be verified.",
    "revoked": "This pass has been revoked.",
    "not_registered": "Participant does not have a registration for this bootcamp.",
    "not_eligible": "Only approved registrations can be marked.",
    "session_closed": "This attendance session is closed.",
    "upload_disabled": "The lead has not allowed students to verify their own pass for this session.",
}
JOIN_MESSAGES = {
    "invalid_code": "That session code is not valid. Check it and try again.",
    "closed": "This attendance session is closed.",
    "inactive": "The lead has paused joining for this session.",
    "expired": "The session QR has expired. Ask the lead to show a new one.",
    "not_registered": "You are not registered for this bootcamp.",
    "not_approved": "Your registration for this bootcamp has not been approved.",
}
QUIZ_SUBMIT_GRACE = timedelta(seconds=30)
MAX_QUIZ_QUESTIONS = 50


class AttendanceScanThrottle(UserRateThrottle):
    scope = "bootcamp_attendance_scan"
    rate = "120/minute"


class AttendanceJoinThrottle(UserRateThrottle):
    scope = "bootcamp_attendance_join"
    rate = "30/minute"


# --------------------------------------------------------------------------- helpers


def is_attendance_admin(user):
    return user.is_staff or user.is_superuser


def require_bootcamp_manager(user, bootcamp):
    if user.role != User.Role.LEAD and not is_attendance_admin(user):
        raise PermissionDenied("Lead access is required to manage attendance.")
    if not is_attendance_admin(user) and bootcamp.created_by_id != user.id:
        raise PermissionDenied("You can only manage attendance for bootcamps you created.")


def managed_bootcamp(request, pk):
    bootcamp = get_object_or_404(Bootcamp, pk=pk)
    require_bootcamp_manager(request.user, bootcamp)
    return bootcamp


def managed_session(request, pk, lock=False):
    queryset = BootcampAttendanceSession.objects.select_related("bootcamp")
    if lock:
        queryset = queryset.select_for_update()
    session = get_object_or_404(queryset, pk=pk)
    require_bootcamp_manager(request.user, session.bootcamp)
    return session


def require_student(user):
    if user.role != User.Role.STUDENT:
        raise PermissionDenied("Only students join attendance sessions.")


def student_session(request, pk):
    """The session and the student's approved registration for its bootcamp."""
    require_student(request.user)
    session = get_object_or_404(BootcampAttendanceSession.objects.select_related("bootcamp"), pk=pk)
    registration = BootcampRegistration.objects.filter(
        bootcamp_id=session.bootcamp_id, user=request.user, status=BootcampRegistration.Status.APPROVED
    ).first()
    if registration is None:
        raise PermissionDenied("This session is for approved participants of the bootcamp.")
    return session, registration


def log_event(actor, bootcamp, action, session=None, registration=None, **details):
    BootcampAttendanceLog.objects.create(
        bootcamp=bootcamp, session=session, registration=registration,
        actor=actor, action=action, details=details,
    )


def approved_registrations(bootcamp_id):
    return BootcampRegistration.objects.filter(bootcamp_id=bootcamp_id, status=BootcampRegistration.Status.APPROVED)


def participant_data(registration):
    return {
        "registration_id": registration.id,
        "name": registration.student_name or registration.user.full_name,
        "username": registration.user.username,
        "college_id": registration.college_id,
        "department": registration.department,
        "year_of_study": registration.year_of_study,
    }


def record_data(record):
    if record is None:
        return None
    return {
        "id": record.id,
        "status": record.status,
        "method": record.method,
        "method_label": BootcampAttendance.Method(record.method).label if record.method in BootcampAttendance.Method.values else record.method,
        "reason": record.reason,
        "marked_at": record.marked_at,
        "marked_by": record.marked_by.full_name if record.marked_by else None,
        "updated_at": record.updated_at,
    }


def session_summary(session):
    approved = approved_registrations(session.bootcamp_id)
    total = approved.count()
    present = session.records.filter(status=BootcampAttendance.Status.PRESENT, registration__in=approved).count()
    passes = session.passes.filter(registration__in=approved)
    return {
        "total_registered": total,
        "joined": passes.count(),
        "quiz_passed": session.quiz_attempts.filter(passed=True, registration__in=approved)
        .values("registration").distinct().count(),
        "present": present,
        "absent": total - present,
        "attendance_percentage": round(present * 100 / total, 1) if total else 0.0,
    }


def session_data(session, lead=True):
    now = timezone.now()
    body = {
        "id": session.id,
        "bootcamp": session.bootcamp_id,
        "bootcamp_title": session.bootcamp.title,
        "title": session.title,
        "session_date": session.session_date,
        "description": session.description,
        "starts_at": session.starts_at,
        "ends_at": session.ends_at,
        "status": session.status,
        "counts_for_certificate": session.counts_for_certificate,
        "allow_student_upload": session.allow_student_upload,
        "quiz": {
            "required": session.quiz_required,
            "status": session.quiz_status,
            "open": session.quiz_open(now),
            "duration_minutes": session.quiz_duration_minutes,
            "question_count": session.quiz_question_count,
            "pass_mark": session.quiz_pass_mark,
            "max_attempts": session.quiz_max_attempts,
            "opens_at": session.quiz_opens_at,
            "closes_at": session.quiz_closes_at,
            "total_questions": session.quiz_questions.count(),
        },
        "created_at": session.created_at,
        "closed_at": session.closed_at,
        "server_time": now,
    }
    if lead:
        body.update(
            join_code=session.join_code,
            join_active=session.join_active,
            join_expires_at=session.join_expires_at,
            qr_validity_minutes=session.qr_validity_minutes,
            accepting_joins=session.accepting_joins(now),
            summary=session_summary(session),
        )
    return body


def note_presence(registration):
    """Keep the registration's overall attendance flag in step with session attendance."""
    if registration.attendance_status == BootcampRegistration.AttendanceStatus.NOT_MARKED:
        registration.attendance_status = BootcampRegistration.AttendanceStatus.PRESENT
        registration.save(update_fields=["attendance_status"])


def verify_response(result, http_status, session, registration=None, record=None):
    body = {"result": result, "detail": VERIFY_MESSAGES[result], "session": session.id}
    if registration is not None:
        body["participant"] = participant_data(registration)
        body["bootcamp"] = {"id": session.bootcamp_id, "title": session.bootcamp.title}
    if record is not None:
        body["attendance"] = record_data(record)
    return Response(body, status=http_status)


def unique_join_code():
    for _ in range(20):
        code = new_join_code()
        if not BootcampAttendanceSession.objects.filter(join_code=code).exists():
            return code
    raise ValidationError({"detail": "Could not generate a session code. Try again."})


def open_join_window(session, now=None):
    now = now or timezone.now()
    start = session.starts_at if session.starts_at and session.starts_at > now else now
    session.join_code = unique_join_code()
    session.join_active = True
    session.join_expires_at = start + timedelta(minutes=session.qr_validity_minutes)


# --------------------------------------------------------------------------- verification service


def verify_pass(session_pk, raw_credential, method, actor, as_student=False):
    """Check a personal attendance pass and, if it is good, mark attendance once.

    This is the only way a pass becomes attendance. Lead camera scans, lead image
    uploads and student uploads all call it; only `method` and `as_student` differ.
    """
    with transaction.atomic():
        session = get_object_or_404(
            BootcampAttendanceSession.objects.select_for_update().select_related("bootcamp"), pk=session_pk
        )
        if not as_student:
            require_bootcamp_manager(actor, session.bootcamp)
        token = parse_pass_payload(raw_credential)
        session_pass = None
        if token:
            session_pass = (
                BootcampSessionPass.objects.select_for_update()
                .select_related("registration__user", "session")
                .filter(token_hash=hash_token(token)).first()
            )
        if session_pass is None:
            # Unknown and malformed tokens get one answer, so guesses reveal nothing.
            return verify_response("invalid", status.HTTP_400_BAD_REQUEST, session)
        registration = session_pass.registration
        if as_student and registration.user_id != actor.id:
            return verify_response("wrong_student", status.HTTP_400_BAD_REQUEST, session)
        if session_pass.session.bootcamp_id != session.bootcamp_id:
            return verify_response("wrong_bootcamp", status.HTTP_400_BAD_REQUEST, session)
        if session_pass.session_id != session.id:
            return verify_response("wrong_session", status.HTTP_400_BAD_REQUEST, session, registration)
        if as_student and not session.allow_student_upload:
            return verify_response("upload_disabled", status.HTTP_403_FORBIDDEN, session, registration)
        if session.status != BootcampAttendanceSession.Status.OPEN:
            return verify_response("session_closed", status.HTTP_409_CONFLICT, session, registration)
        if session_pass.status == BootcampSessionPass.Status.USED:
            existing = BootcampAttendance.objects.select_related("marked_by").filter(
                session=session, registration=registration
            ).first()
            return verify_response("already_marked", status.HTTP_409_CONFLICT, session, registration, existing)
        if session_pass.status == BootcampSessionPass.Status.REVOKED:
            return verify_response("revoked", status.HTTP_400_BAD_REQUEST, session, registration)
        if session_pass.status != BootcampSessionPass.Status.READY:
            return verify_response("incomplete", status.HTTP_400_BAD_REQUEST, session, registration)
        now = timezone.now()
        if session_pass.expires_at and now > session_pass.expires_at:
            return verify_response("expired", status.HTTP_400_BAD_REQUEST, session, registration)
        if registration.status != BootcampRegistration.Status.APPROVED:
            return verify_response("not_eligible", status.HTTP_400_BAD_REQUEST, session, registration)
        try:
            with transaction.atomic():
                record = BootcampAttendance.objects.create(
                    session=session, registration=registration, status=BootcampAttendance.Status.PRESENT,
                    method=method, marked_by=None if as_student else actor, session_pass=session_pass,
                    marked_at=now,
                )
        except IntegrityError:
            # One record per (session, registration) is enforced by the database, so a
            # repeated or simultaneous verification lands here instead of a duplicate.
            existing = BootcampAttendance.objects.select_related("marked_by").get(
                session=session, registration=registration
            )
            return verify_response("already_marked", status.HTTP_409_CONFLICT, session, registration, existing)
        session_pass.status = BootcampSessionPass.Status.USED
        session_pass.used_at = now
        session_pass.save(update_fields=["status", "used_at"])
        note_presence(registration)
        log_event(actor, session.bootcamp, "verified", session=session, registration=registration, method=method)
    return verify_response("marked", status.HTTP_201_CREATED, session, registration, record)


# --------------------------------------------------------------------------- session settings


class SessionWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=120)
    session_date = serializers.DateField()
    description = serializers.CharField(required=False, allow_blank=True, default="")
    status = serializers.ChoiceField(
        choices=BootcampAttendanceSession.Status.choices, required=False,
        default=BootcampAttendanceSession.Status.OPEN,
    )
    starts_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    ends_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    qr_validity_minutes = serializers.IntegerField(min_value=1, max_value=720, required=False, default=15)
    join_active = serializers.BooleanField(required=False, default=True)
    allow_student_upload = serializers.BooleanField(required=False, default=True)
    counts_for_certificate = serializers.BooleanField(required=False, default=True)
    quiz_required = serializers.BooleanField(required=False, default=False)
    quiz_status = serializers.ChoiceField(
        choices=BootcampAttendanceSession.QuizStatus.choices, required=False,
        default=BootcampAttendanceSession.QuizStatus.DRAFT,
    )
    quiz_duration_minutes = serializers.IntegerField(min_value=1, max_value=180, required=False, default=10)
    quiz_question_count = serializers.IntegerField(min_value=0, max_value=MAX_QUIZ_QUESTIONS, required=False, default=0)
    quiz_pass_mark = serializers.IntegerField(min_value=0, max_value=100, required=False, default=60)
    quiz_max_attempts = serializers.IntegerField(min_value=1, max_value=5, required=False, default=1)
    quiz_opens_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    quiz_closes_at = serializers.DateTimeField(required=False, allow_null=True, default=None)


SETTING_FIELDS = (
    "starts_at", "ends_at", "qr_validity_minutes", "allow_student_upload", "counts_for_certificate",
    "quiz_required", "quiz_duration_minutes", "quiz_question_count", "quiz_pass_mark", "quiz_max_attempts",
    "quiz_opens_at", "quiz_closes_at",
)


def check_session_rules(session):
    if session.starts_at and session.ends_at and session.ends_at <= session.starts_at:
        raise ValidationError({"ends_at": "The session must end after it starts."})
    if session.quiz_opens_at and session.quiz_closes_at and session.quiz_closes_at <= session.quiz_opens_at:
        raise ValidationError({"quiz_closes_at": "The quiz must close after it opens."})
    if session.quiz_status == BootcampAttendanceSession.QuizStatus.PUBLISHED and not session.quiz_questions.exists():
        raise ValidationError({"quiz_status": "Add at least one question before publishing the quiz."})
    if session.quiz_required and session.quiz_status == BootcampAttendanceSession.QuizStatus.CLOSED:
        raise ValidationError({"quiz_status": "A mandatory quiz cannot be closed; make it optional first."})


class AttendanceBootcampListView(APIView):
    """Bootcamps whose attendance the current user may manage."""

    def get(self, request):
        user = request.user
        if user.role != User.Role.LEAD and not is_attendance_admin(user):
            raise PermissionDenied("Lead access is required to manage attendance.")
        bootcamps = Bootcamp.objects.all() if is_attendance_admin(user) else Bootcamp.objects.filter(created_by=user)
        rows = []
        for bootcamp in bootcamps.order_by("-starts_at"):
            rows.append({
                "id": bootcamp.id,
                "title": bootcamp.title,
                "starts_at": bootcamp.starts_at,
                "ends_at": bootcamp.ends_at,
                "approved_registrations": bootcamp.registrations.filter(
                    status=BootcampRegistration.Status.APPROVED
                ).count(),
                "pending_registrations": bootcamp.registrations.filter(
                    status=BootcampRegistration.Status.PENDING
                ).count(),
                "session_count": bootcamp.attendance_sessions.count(),
            })
        return Response(rows)


class AttendanceSessionListView(APIView):
    def get(self, request, pk):
        bootcamp = managed_bootcamp(request, pk)
        return Response([session_data(session) for session in bootcamp.attendance_sessions.all()])

    def post(self, request, pk):
        bootcamp = managed_bootcamp(request, pk)
        serializer = SessionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data["quiz_status"] == BootcampAttendanceSession.QuizStatus.PUBLISHED:
            raise ValidationError({"quiz_status": "Add quiz questions to the session before publishing the quiz."})
        with transaction.atomic():
            session = BootcampAttendanceSession(
                bootcamp=bootcamp,
                title=data["title"].strip(),
                session_date=data["session_date"],
                description=data["description"].strip(),
                status=data["status"],
                closed_at=timezone.now() if data["status"] == BootcampAttendanceSession.Status.CLOSED else None,
                created_by=request.user,
                quiz_status=data["quiz_status"],
                **{field: data[field] for field in SETTING_FIELDS},
            )
            check_session_rules(session)
            open_join_window(session)
            session.join_active = data["join_active"]
            session.save()
            log_event(request.user, bootcamp, "session_created", session=session, status=session.status)
        return Response(session_data(session), status=status.HTTP_201_CREATED)


class AttendanceSessionDetailView(APIView):
    def get(self, request, pk):
        return Response(session_data(managed_session(request, pk)))

    def patch(self, request, pk):
        with transaction.atomic():
            session = managed_session(request, pk, lock=True)
            serializer = SessionWriteSerializer(data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            data = {key: value for key, value in serializer.validated_data.items() if key in request.data}
            changed = sorted(data)
            for field in ("title", "description"):
                if field in data:
                    setattr(session, field, data[field].strip())
            for field in ("session_date", "join_active", "quiz_status") + SETTING_FIELDS:
                if field in data:
                    setattr(session, field, data[field])
            if "status" in data and data["status"] != session.status:
                session.status = data["status"]
                closing = session.status == BootcampAttendanceSession.Status.CLOSED
                session.closed_at = timezone.now() if closing else None
                log_event(
                    request.user, session.bootcamp, "session_closed" if closing else "session_reopened",
                    session=session,
                )
            if "quiz_required" in data and session.quiz_attempts.exists():
                raise ValidationError({"quiz_required": "Students have already attempted this quiz."})
            check_session_rules(session)
            session.save()
            if "quiz_required" in data and not session.quiz_required:
                # Joined students who were waiting on the quiz now get their pass.
                for waiting in session.passes.select_related("session").filter(
                    status=BootcampSessionPass.Status.AWAITING_QUIZ
                ):
                    waiting.issue()
                    waiting.save()
            if changed:
                log_event(request.user, session.bootcamp, "session_updated", session=session, fields=changed)
        return Response(session_data(session))


class AttendanceSessionCodeView(APIView):
    """Start a new join window with a fresh code; the previous session QR stops working."""

    def post(self, request, pk):
        with transaction.atomic():
            session = managed_session(request, pk, lock=True)
            if session.status != BootcampAttendanceSession.Status.OPEN:
                raise ValidationError({"detail": "Reopen the session before showing a new QR."})
            minutes = request.data.get("qr_validity_minutes")
            if minutes not in (None, ""):
                session.qr_validity_minutes = serializers.IntegerField(min_value=1, max_value=720).run_validation(minutes)
            open_join_window(session)
            session.save()
            log_event(request.user, session.bootcamp, "session_qr_regenerated", session=session)
        return Response(session_data(session))


# --------------------------------------------------------------------------- quiz: lead


def quiz_question_data(question, with_answer):
    body = {
        "id": question.id, "kind": question.kind, "text": question.text,
        "options": question.options if question.kind == BootcampQuizQuestion.Kind.MCQ else [],
        "points": question.points,
    }
    if with_answer:
        body["correct_answer"] = question.correct_answer
    return body


def clean_quiz_question(raw, index):
    label = "Question {}".format(index + 1)
    if not isinstance(raw, dict):
        raise ValidationError({"questions": "{} is not valid.".format(label)})
    kind = raw.get("kind")
    if kind not in BootcampQuizQuestion.Kind.values:
        raise ValidationError({"questions": "{}: choose multiple choice, true/false or short answer.".format(label)})
    text = str(raw.get("text") or "").strip()
    if not text or len(text) > 1000:
        raise ValidationError({"questions": "{}: enter the question (up to 1000 characters).".format(label)})
    try:
        points = int(raw.get("points") or 1)
    except (TypeError, ValueError):
        points = 0
    if not 1 <= points <= 20:
        raise ValidationError({"questions": "{}: points must be between 1 and 20.".format(label)})
    answer = raw.get("correct_answer")
    options = []
    if kind == BootcampQuizQuestion.Kind.MCQ:
        options = [str(option).strip() for option in (raw.get("options") or []) if str(option).strip()]
        if not 2 <= len(options) <= 8 or len({option.lower() for option in options}) != len(options):
            raise ValidationError({"questions": "{}: give 2 to 8 different options.".format(label)})
        if isinstance(answer, bool) or not isinstance(answer, int) or not 0 <= answer < len(options):
            raise ValidationError({"questions": "{}: mark the correct option.".format(label)})
    elif kind == BootcampQuizQuestion.Kind.TRUE_FALSE:
        if not isinstance(answer, bool):
            raise ValidationError({"questions": "{}: mark the answer true or false.".format(label)})
    else:
        if isinstance(answer, str):
            answer = [answer]
        accepted = [str(item).strip() for item in (answer or []) if str(item).strip()] if isinstance(answer, list) else []
        if not 1 <= len(accepted) <= 10:
            raise ValidationError({"questions": "{}: give 1 to 10 accepted answers.".format(label)})
        answer = accepted
    return {"kind": kind, "text": text, "options": options, "correct_answer": answer, "points": points, "position": index}


class AttendanceQuizView(APIView):
    """The lead's view of a session quiz, and replacing its questions."""

    def get(self, request, pk):
        session = managed_session(request, pk)
        attempts = session.quiz_attempts.select_related("registration__user").order_by("-started_at")
        return Response({
            "session": session_data(session),
            "questions": [quiz_question_data(question, True) for question in session.quiz_questions.all()],
            "attempts": [
                dict(participant_data(attempt.registration), attempt=attempt.attempt_number, status=attempt.status,
                     score=attempt.score, total=attempt.total, percentage=attempt.percentage, passed=attempt.passed,
                     auto_submitted=attempt.auto_submitted, started_at=attempt.started_at,
                     submitted_at=attempt.submitted_at)
                for attempt in attempts
            ],
        })

    def put(self, request, pk):
        raw = request.data.get("questions")
        if not isinstance(raw, list) or not raw:
            raise ValidationError({"questions": "Add at least one question."})
        if len(raw) > MAX_QUIZ_QUESTIONS:
            raise ValidationError({"questions": "A quiz can have up to {} questions.".format(MAX_QUIZ_QUESTIONS)})
        cleaned = [clean_quiz_question(item, index) for index, item in enumerate(raw)]
        with transaction.atomic():
            session = managed_session(request, pk, lock=True)
            if session.quiz_attempts.exists():
                raise ValidationError({"detail": "Students have already attempted this quiz, so its questions are locked."})
            session.quiz_questions.all().delete()
            BootcampQuizQuestion.objects.bulk_create(
                [BootcampQuizQuestion(session=session, **item) for item in cleaned]
            )
            log_event(request.user, session.bootcamp, "quiz_updated", session=session, questions=len(cleaned))
        return self.get(request, pk)


# --------------------------------------------------------------------------- lead: marking


class AttendanceScanView(APIView):
    """Verify a personal pass scanned by the lead's camera or decoded from an uploaded image."""

    throttle_classes = [AttendanceScanThrottle]

    def post(self, request, pk):
        method = request.data.get("method", BootcampAttendance.Method.CAMERA)
        if method not in (BootcampAttendance.Method.CAMERA, BootcampAttendance.Method.UPLOAD):
            raise ValidationError({"method": "Use camera or upload."})
        return verify_pass(pk, request.data.get("credential"), method, request.user)


class AttendanceManualView(APIView):
    """The lead-assisted path: mark or correct a participant by hand, always with a reason.

    Allowed on open and closed sessions. Every change is written to BootcampAttendanceLog.
    """

    def post(self, request, pk):
        new_status = request.data.get("status", BootcampAttendance.Status.PRESENT)
        if new_status not in BootcampAttendance.Status.values:
            raise ValidationError({"status": "Use present or absent."})
        reason = str(request.data.get("reason", "")).strip()[:500]
        if not reason:
            raise ValidationError({"reason": "Give a reason for marking attendance by hand."})
        try:
            registration_id = serializers.IntegerField(min_value=1).run_validation(request.data.get("registration"))
        except ValidationError:
            raise ValidationError({"detail": "Select a valid participant."})

        with transaction.atomic():
            session = managed_session(request, pk, lock=True)
            registration = (
                BootcampRegistration.objects.select_related("user")
                .filter(pk=registration_id, bootcamp_id=session.bootcamp_id).first()
            )
            if registration is None:
                return verify_response("not_registered", status.HTTP_404_NOT_FOUND, session)
            if registration.status != BootcampRegistration.Status.APPROVED:
                return verify_response("not_eligible", status.HTTP_400_BAD_REQUEST, session, registration)

            record = (
                BootcampAttendance.objects.select_for_update().select_related("marked_by")
                .filter(session=session, registration=registration).first()
            )
            if record is None:
                try:
                    with transaction.atomic():
                        record = BootcampAttendance.objects.create(
                            session=session, registration=registration, status=new_status,
                            method=BootcampAttendance.Method.MANUAL, marked_by=request.user, reason=reason,
                        )
                except IntegrityError:
                    existing = BootcampAttendance.objects.select_related("marked_by").get(
                        session=session, registration=registration
                    )
                    return verify_response("already_marked", status.HTTP_409_CONFLICT, session, registration, existing)
                if new_status == BootcampAttendance.Status.PRESENT:
                    note_presence(registration)
                log_event(
                    request.user, session.bootcamp, "manual_marked", session=session,
                    registration=registration, status=new_status, reason=reason,
                )
                return verify_response("marked", status.HTTP_201_CREATED, session, registration, record)

            if record.status == new_status:
                return verify_response("already_marked", status.HTTP_409_CONFLICT, session, registration, record)
            previous = record.status
            record.status = new_status
            record.method = BootcampAttendance.Method.MANUAL
            record.marked_by = request.user
            record.reason = reason
            record.save(update_fields=["status", "method", "marked_by", "reason", "updated_at"])
            if new_status == BootcampAttendance.Status.PRESENT:
                note_presence(registration)
            log_event(
                request.user, session.bootcamp, "corrected", session=session, registration=registration,
                from_status=previous, to_status=new_status, reason=reason,
            )
        body = verify_response("marked", status.HTTP_200_OK, session, registration, record).data
        body.update(result="corrected", detail="Attendance corrected.")
        return Response(body)


# --------------------------------------------------------------------------- lead: records


def session_rows(session):
    registrations = (
        BootcampRegistration.objects.filter(bootcamp_id=session.bootcamp_id)
        .exclude(status=BootcampRegistration.Status.REJECTED)
        .select_related("user")
        .order_by("student_name", "user__full_name", "id")
    )
    records = {record.registration_id: record for record in session.records.select_related("marked_by")}
    passes = {item.registration_id: item for item in session.passes.all()}
    best = {}
    for attempt in session.quiz_attempts.exclude(status=BootcampQuizAttempt.Status.IN_PROGRESS):
        current = best.get(attempt.registration_id)
        if current is None or attempt.percentage > current.percentage:
            best[attempt.registration_id] = attempt
    rows = []
    for registration in registrations:
        record = records.get(registration.id)
        session_pass = passes.get(registration.id)
        attempt = best.get(registration.id)
        row = participant_data(registration)
        row.update(
            email=registration.user.email,
            registration_status=registration.status,
            pass_status=session_pass.status if session_pass else "not_joined",
            joined_at=session_pass.joined_at if session_pass else None,
            quiz=({"percentage": attempt.percentage, "passed": attempt.passed} if attempt else None),
            attendance=record_data(record),
        )
        rows.append(row)
    return rows


class AttendanceRecordListView(APIView):
    def get(self, request, pk):
        session = managed_session(request, pk)
        return Response({"session": session_data(session), "participants": session_rows(session)})


def csv_cell(value):
    text = "" if value is None else str(value)
    # Stop spreadsheet apps from treating participant-entered text as a formula.
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def csv_response(filename):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="{}"'.format(filename)
    return response


class AttendanceExportView(APIView):
    def get(self, request, pk):
        session = managed_session(request, pk)
        response = csv_response("attendance-bootcamp{}-session{}.csv".format(session.bootcamp_id, session.id))
        writer = csv.writer(response)
        writer.writerow([
            "Bootcamp", "Session", "Session date", "Student name", "Username", "College ID",
            "Department", "Year", "Email", "Joined", "Quiz score %", "Attendance", "Marked at",
            "Marked by", "Method", "Reason",
        ])
        for row in session_rows(session):
            if row["registration_status"] != BootcampRegistration.Status.APPROVED:
                continue
            record = row["attendance"]
            present = bool(record) and record["status"] == BootcampAttendance.Status.PRESENT
            writer.writerow([csv_cell(value) for value in (
                session.bootcamp.title, session.title, session.session_date, row["name"],
                row["username"], row["college_id"], row["department"], row["year_of_study"],
                row["email"], "Yes" if row["joined_at"] else "No",
                row["quiz"]["percentage"] if row["quiz"] else "",
                "Present" if present else "Absent",
                timezone.localtime(record["marked_at"]).isoformat() if record else "",
                record["marked_by"] or "" if record else "", record["method_label"] if record else "",
                record["reason"] if record else "",
            )])
        log_event(request.user, session.bootcamp, "exported", session=session)
        return response


# --------------------------------------------------------------------------- lead: bootcamp overview


def bootcamp_attendance_rows(bootcamp):
    sessions = list(bootcamp.attendance_sessions.all())
    registrations = list(approved_registrations(bootcamp.id).select_related("user").order_by("student_name", "id"))
    marks = defaultdict(dict)
    for record in BootcampAttendance.objects.filter(session__bootcamp=bootcamp).select_related("marked_by"):
        marks[record.registration_id][record.session_id] = record
    passed = set(
        BootcampQuizAttempt.objects.filter(session__bootcamp=bootcamp, passed=True)
        .values_list("registration_id", "session_id")
    )
    rows = []
    for registration in registrations:
        per_session = {}
        attended = 0
        for session in sessions:
            record = marks[registration.id].get(session.id)
            per_session[str(session.id)] = record.status if record else "not_marked"
            if record and record.status == BootcampAttendance.Status.PRESENT:
                attended += 1
        row = participant_data(registration)
        row.update(
            email=registration.user.email,
            sessions=per_session,
            attended_sessions=attended,
            quiz_passes=sum(1 for session in sessions if (registration.id, session.id) in passed),
        )
        rows.append(row)
    return sessions, rows


class BootcampAttendanceDashboardView(APIView):
    def get(self, request, pk):
        bootcamp = managed_bootcamp(request, pk)
        sessions, rows = bootcamp_attendance_rows(bootcamp)
        registered = len(rows)
        attended = sum(1 for row in rows if row["attended_sessions"])
        possible = registered * len(sessions)
        marked = sum(row["attended_sessions"] for row in rows)
        return Response({
            "bootcamp": {"id": bootcamp.id, "title": bootcamp.title},
            "sessions": [session_data(session) for session in sessions],
            "participants": rows,
            "pending_registrations": bootcamp.registrations.filter(status=BootcampRegistration.Status.PENDING).count(),
            "summary": {
                "registered": registered,
                "attended": attended,
                "absent": registered - attended,
                "task_completions": sum(row["quiz_passes"] for row in rows),
                "attendance_percentage": round(attended * 100 / registered, 1) if registered else 0.0,
                "session_attendance_percentage": round(marked * 100 / possible, 1) if possible else 0.0,
            },
        })


class BootcampAttendanceExportView(APIView):
    def get(self, request, pk):
        bootcamp = managed_bootcamp(request, pk)
        sessions, rows = bootcamp_attendance_rows(bootcamp)
        response = csv_response("attendance-bootcamp{}.csv".format(bootcamp.id))
        writer = csv.writer(response)
        writer.writerow(
            ["Student name", "Username", "College ID", "Department", "Year", "Email"]
            + ["{} ({})".format(session.title, session.session_date) for session in sessions]
            + ["Sessions attended", "Quizzes passed"]
        )
        labels = {"present": "Present", "absent": "Absent", "not_marked": "Absent"}
        for row in rows:
            writer.writerow([csv_cell(value) for value in (
                [row["name"], row["username"], row["college_id"], row["department"], row["year_of_study"], row["email"]]
                + [labels[row["sessions"][str(session.id)]] for session in sessions]
                + [row["attended_sessions"], row["quiz_passes"]]
            )])
        log_event(request.user, bootcamp, "exported")
        return response


class BootcampAttendanceLogView(APIView):
    def get(self, request, pk):
        bootcamp = managed_bootcamp(request, pk)
        logs = bootcamp.attendance_logs.select_related("actor", "session", "registration__user")[:300]
        return Response([
            {
                "id": log.id,
                "action": log.action,
                "actor": log.actor.full_name if log.actor else None,
                "session": log.session.title if log.session else None,
                "participant": (log.registration.student_name or log.registration.user.full_name) if log.registration else None,
                "details": log.details,
                "created_at": log.created_at,
            }
            for log in logs
        ])


# --------------------------------------------------------------------------- certificate eligibility


def certificate_eligibility(bootcamp):
    """Who may receive a bootcamp certificate, from verified attendance only.

    Counts present records in sessions marked "counts for certificate". The lead sets how
    many are needed (Bootcamp.min_sessions_for_certificate); by default, all of them.
    """
    counted = list(bootcamp.attendance_sessions.filter(counts_for_certificate=True).values_list("id", flat=True))
    required = len(counted)
    if bootcamp.min_sessions_for_certificate:
        required = min(bootcamp.min_sessions_for_certificate, len(counted))
    present = defaultdict(int)
    for registration_id in BootcampAttendance.objects.filter(
        session_id__in=counted, status=BootcampAttendance.Status.PRESENT
    ).values_list("registration_id", flat=True):
        present[registration_id] += 1
    certificates = {
        certificate.recipient_id: certificate
        for certificate in Certificate.objects.filter(bootcamp=bootcamp).exclude(status=Certificate.Status.REVOKED)
    }
    eligible, ineligible, changed = [], [], []
    registrations = (
        bootcamp.registrations.exclude(status=BootcampRegistration.Status.REJECTED)
        .select_related("user").order_by("student_name", "id")
    )
    for registration in registrations:
        attended = present[registration.id]
        reason = ""
        if registration.status != BootcampRegistration.Status.APPROVED:
            reason = "Registration has not been approved."
        elif not counted:
            reason = "No attendance session counts toward the certificate yet."
        elif attended < required:
            reason = "Verified attendance in {} of the {} required session{}.".format(
                attended, required, "" if required == 1 else "s"
            )
        is_eligible = not reason
        if registration.certificate_eligible != is_eligible:
            registration.certificate_eligible = is_eligible
            changed.append(registration)
        certificate = certificates.get(registration.user_id)
        row = participant_data(registration)
        row.update(
            user_id=registration.user_id,
            email=registration.user.email,
            attended_sessions=attended,
            required_sessions=required,
            certificate=(
                {"id": certificate.id, "certificate_id": certificate.certificate_id, "status": certificate.status}
                if certificate else None
            ),
        )
        if is_eligible:
            eligible.append(row)
        else:
            row["reason"] = reason
            ineligible.append(row)
    if changed:
        # Keep the stored flag, which older screens read, in step with the attendance rule.
        BootcampRegistration.objects.bulk_update(changed, ["certificate_eligible"])
    return {
        "counted_sessions": len(counted),
        "required_sessions": required,
        "min_sessions_for_certificate": bootcamp.min_sessions_for_certificate,
        "certificate_available": bootcamp.certificate_available,
        "eligible": eligible,
        "ineligible": ineligible,
    }


class BootcampCertificateEligibilityView(APIView):
    def get(self, request, pk):
        bootcamp = managed_bootcamp(request, pk)
        return Response(certificate_eligibility(bootcamp))

    def patch(self, request, pk):
        bootcamp = managed_bootcamp(request, pk)
        value = request.data.get("min_sessions_for_certificate")
        if value in (None, "", 0, "0"):
            bootcamp.min_sessions_for_certificate = None
        else:
            bootcamp.min_sessions_for_certificate = serializers.IntegerField(min_value=1, max_value=500).run_validation(value)
        bootcamp.save(update_fields=["min_sessions_for_certificate"])
        log_event(request.user, bootcamp, "certificate_rule_updated", min_sessions=bootcamp.min_sessions_for_certificate)
        return Response(certificate_eligibility(bootcamp))


# --------------------------------------------------------------------------- student


def best_attempt(attempts):
    finished = [attempt for attempt in attempts if attempt.status != BootcampQuizAttempt.Status.IN_PROGRESS]
    return max(finished, key=lambda attempt: (attempt.passed, attempt.percentage), default=None)


def expire_overdue_attempt(attempt, now):
    """An attempt left open past its deadline is closed with the answers it has."""
    if attempt.status == BootcampQuizAttempt.Status.IN_PROGRESS and now > attempt.deadline + QUIZ_SUBMIT_GRACE:
        with transaction.atomic():
            grade_attempt(attempt, {}, now, auto=True, expired=True)
        return True
    return False


def student_state(session, registration):
    """Everything the student's attendance screen needs for one session."""
    now = timezone.now()
    session_pass = BootcampSessionPass.objects.filter(session=session, registration=registration).first()
    attempts = list(session.quiz_attempts.filter(registration=registration))
    for attempt in attempts:
        expire_overdue_attempt(attempt, now)
    active = next((attempt for attempt in attempts if attempt.status == BootcampQuizAttempt.Status.IN_PROGRESS), None)
    best = best_attempt(attempts)
    record = BootcampAttendance.objects.filter(session=session, registration=registration).select_related("marked_by").first()
    used = len(attempts)
    can_start = (
        session_pass is not None and session.quiz_open(now) and active is None
        and used < session.quiz_max_attempts and not (best and best.passed)
    )
    pass_body = None
    if session_pass:
        expired = bool(session_pass.expires_at and now > session_pass.expires_at)
        pass_body = {
            "status": session_pass.status,
            "joined_at": session_pass.joined_at,
            "issued_at": session_pass.issued_at,
            "expires_at": session_pass.expires_at,
            "expired": expired,
            "used_at": session_pass.used_at,
            "qr_payload": None if expired else session_pass.qr_payload,
        }
    body = {
        "session": session_data(session, lead=False),
        "registration": registration.id,
        "participant_name": registration.student_name or registration.user.full_name,
        "joined": session_pass is not None,
        "pass": pass_body,
        "quiz": {
            "attempts_used": used,
            "can_start": can_start,
            "best": {"score": best.score, "total": best.total, "percentage": best.percentage, "passed": best.passed} if best else None,
            "active_attempt": attempt_body(active) if active else None,
        },
        "attendance": record_data(record),
    }
    return body


def attempt_body(attempt):
    questions = {question.id: question for question in BootcampQuizQuestion.objects.filter(pk__in=attempt.question_ids)}
    return {
        "id": attempt.id,
        "attempt_number": attempt.attempt_number,
        "started_at": attempt.started_at,
        "deadline": attempt.deadline,
        "server_time": timezone.now(),
        "questions": [quiz_question_data(questions[qid], False) for qid in attempt.question_ids if qid in questions],
    }


class StudentAttendanceJoinView(APIView):
    """Join a session from its QR, a join link or a typed code."""

    throttle_classes = [AttendanceJoinThrottle]

    def post(self, request):
        require_student(request.user)
        method = request.data.get("method", BootcampSessionPass.JoinMethod.CODE)
        if method not in BootcampSessionPass.JoinMethod.values:
            method = BootcampSessionPass.JoinMethod.CODE
        code = normalize_join_code(request.data.get("code"))

        def refuse(reason, http_status):
            return Response({"result": reason, "detail": JOIN_MESSAGES[reason]}, status=http_status)

        session = (
            BootcampAttendanceSession.objects.select_related("bootcamp").filter(join_code=code).first()
            if code else None
        )
        if session is None:
            return refuse("invalid_code", status.HTTP_404_NOT_FOUND)
        registration = BootcampRegistration.objects.select_related("user").filter(
            bootcamp_id=session.bootcamp_id, user=request.user
        ).first()
        if registration is None:
            return refuse("not_registered", status.HTTP_403_FORBIDDEN)
        if registration.status != BootcampRegistration.Status.APPROVED:
            return refuse("not_approved", status.HTTP_403_FORBIDDEN)
        existing = BootcampSessionPass.objects.filter(session=session, registration=registration).first()
        if existing is None:
            now = timezone.now()
            if session.status != BootcampAttendanceSession.Status.OPEN:
                return refuse("closed", status.HTTP_409_CONFLICT)
            if not session.join_active:
                return refuse("inactive", status.HTTP_409_CONFLICT)
            if not session.accepting_joins(now):
                return refuse("expired", status.HTTP_409_CONFLICT)
            session_pass = BootcampSessionPass(session=session, registration=registration, join_method=method, joined_at=now)
            if not session.quiz_required:
                session_pass.issue(now)
            try:
                with transaction.atomic():
                    session_pass.save()
            except IntegrityError:
                pass  # joined from another device at the same moment; the first join stands
            else:
                log_event(request.user, session.bootcamp, "joined", session=session, registration=registration, method=method)
        body = student_state(session, registration)
        body["result"] = "joined" if existing is None else "already_joined"
        return Response(body, status=status.HTTP_201_CREATED if existing is None else status.HTTP_200_OK)


class StudentAttendanceSessionsView(APIView):
    """The student's sessions across their approved bootcamps, newest first."""

    def get(self, request):
        require_student(request.user)
        registrations = BootcampRegistration.objects.filter(
            user=request.user, status=BootcampRegistration.Status.APPROVED
        ).select_related("user", "bootcamp")
        bootcamp_id = request.query_params.get("bootcamp")
        if bootcamp_id:
            registrations = registrations.filter(bootcamp_id=bootcamp_id if str(bootcamp_id).isdigit() else 0)
        rows = []
        for registration in registrations:
            joined = set(registration.session_passes.values_list("session_id", flat=True))
            marked = set(registration.attendance_records.values_list("session_id", flat=True))
            for session in registration.bootcamp.attendance_sessions.filter(pk__in=joined | marked):
                rows.append(student_state(session, registration))
        rows.sort(key=lambda row: (str(row["session"]["session_date"]), row["session"]["id"]), reverse=True)
        return Response(rows)


class StudentAttendanceStatusView(APIView):
    def get(self, request, pk):
        session, registration = student_session(request, pk)
        return Response(student_state(session, registration))


def grade_attempt(attempt, answers, now, auto=False, expired=False):
    questions = {question.id: question for question in BootcampQuizQuestion.objects.filter(pk__in=attempt.question_ids)}
    score = total = 0
    for qid in attempt.question_ids:
        question = questions.get(qid)
        if question is None:
            continue
        total += question.points
        value = answers.get(str(qid))
        if question.kind == BootcampQuizQuestion.Kind.MCQ:
            correct = isinstance(value, int) and not isinstance(value, bool) and value == question.correct_answer
        elif question.kind == BootcampQuizQuestion.Kind.TRUE_FALSE:
            correct = isinstance(value, bool) and value == question.correct_answer
        else:
            given = " ".join(str(value or "").split()).casefold()
            correct = bool(given) and given in {" ".join(item.split()).casefold() for item in question.correct_answer}
        if correct:
            score += question.points
    attempt.answers = answers
    attempt.score = score
    attempt.total = total
    attempt.percentage = round(score * 100 / total, 1) if total else 0.0
    session = attempt.session
    attempt.passed = (not expired) and total > 0 and attempt.percentage >= session.quiz_pass_mark
    attempt.status = BootcampQuizAttempt.Status.EXPIRED if expired else BootcampQuizAttempt.Status.SUBMITTED
    attempt.auto_submitted = auto
    attempt.submitted_at = now
    attempt.save()
    if attempt.passed:
        session_pass = BootcampSessionPass.objects.select_for_update().select_related("session").filter(
            session=session, registration=attempt.registration
        ).first()
        if session_pass and session_pass.status == BootcampSessionPass.Status.AWAITING_QUIZ:
            session_pass.issue(now)
            session_pass.save()


def clean_answers(raw):
    if not isinstance(raw, dict):
        return {}
    cleaned = {}
    for key, value in list(raw.items())[:MAX_QUIZ_QUESTIONS]:
        if isinstance(value, (bool, int)) or value is None:
            cleaned[str(key)] = value
        else:
            cleaned[str(key)] = str(value)[:500]
    return cleaned


class StudentQuizStartView(APIView):
    def post(self, request, pk):
        session, registration = student_session(request, pk)
        now = timezone.now()
        with transaction.atomic():
            session = BootcampAttendanceSession.objects.select_for_update().select_related("bootcamp").get(pk=session.pk)
            if not BootcampSessionPass.objects.filter(session=session, registration=registration).exists():
                raise ValidationError({"detail": "Join the session with its QR or code before starting the quiz."})
            attempts = list(session.quiz_attempts.select_for_update().filter(registration=registration))
            for attempt in attempts:
                expire_overdue_attempt(attempt, now)
            active = next((a for a in attempts if a.status == BootcampQuizAttempt.Status.IN_PROGRESS), None)
            if active:
                return Response(student_state(session, registration))
            if not session.quiz_open(now):
                raise ValidationError({"detail": "This quiz is not open right now."})
            if any(attempt.passed for attempt in attempts):
                raise ValidationError({"detail": "You have already passed this quiz."})
            if len(attempts) >= session.quiz_max_attempts:
                raise ValidationError({"detail": "You have used all your attempts for this quiz."})
            question_ids = list(session.quiz_questions.values_list("id", flat=True))
            if not question_ids:
                raise ValidationError({"detail": "This quiz has no questions yet."})
            count = session.quiz_question_count
            chosen = random.SystemRandom().sample(question_ids, count if 0 < count < len(question_ids) else len(question_ids))
            deadline = now + timedelta(minutes=session.quiz_duration_minutes)
            if session.quiz_closes_at and session.quiz_closes_at < deadline:
                deadline = session.quiz_closes_at
            BootcampQuizAttempt.objects.create(
                session=session, registration=registration, attempt_number=len(attempts) + 1,
                question_ids=chosen, started_at=now, deadline=deadline,
            )
            log_event(request.user, session.bootcamp, "quiz_started", session=session, registration=registration)
        return Response(student_state(session, registration), status=status.HTTP_201_CREATED)


class StudentQuizSubmitView(APIView):
    def post(self, request, pk):
        session, registration = student_session(request, pk)
        answers = clean_answers(request.data.get("answers"))
        auto = bool(request.data.get("auto_submitted"))
        now = timezone.now()
        with transaction.atomic():
            attempt = (
                BootcampQuizAttempt.objects.select_for_update().select_related("session", "registration")
                .filter(session=session, registration=registration, status=BootcampQuizAttempt.Status.IN_PROGRESS)
                .first()
            )
            if attempt is None:
                raise ValidationError({"detail": "There is no quiz in progress to submit."})
            late = now > attempt.deadline + QUIZ_SUBMIT_GRACE
            # The deadline is the server's: answers arriving after it (plus a short grace for
            # the network) are not graded.
            grade_attempt(attempt, {} if late else answers, now, auto=auto or late, expired=late)
            log_event(
                request.user, session.bootcamp, "quiz_submitted", session=session, registration=registration,
                percentage=attempt.percentage, passed=attempt.passed, late=late,
            )
        body = student_state(session, registration)
        body["result"] = {
            "score": attempt.score, "total": attempt.total, "percentage": attempt.percentage,
            "passed": attempt.passed, "late": late, "pass_mark": session.quiz_pass_mark,
        }
        return Response(body)


class StudentVerifyPassView(APIView):
    """The student uploads their own pass image; the decoded payload is verified as usual."""

    throttle_classes = [AttendanceScanThrottle]

    def post(self, request, pk):
        session, registration = student_session(request, pk)
        response = verify_pass(
            session.pk, request.data.get("credential"), BootcampAttendance.Method.STUDENT_UPLOAD,
            request.user, as_student=True,
        )
        response.data["state"] = student_state(session, registration)
        return response
