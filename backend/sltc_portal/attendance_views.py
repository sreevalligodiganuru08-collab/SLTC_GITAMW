"""API for QR-code bootcamp attendance. See attendance_models.py for the credential design.

Who may do what:
- The lead who created a bootcamp, or a staff/superuser account, manages its attendance
  sessions, scans passes, corrects records and exports CSV. Other leads are refused.
- A student may only read the pass and attendance history of their own registration.
"""

import csv

from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from .attendance_models import (
    BootcampAttendance,
    BootcampAttendanceCredential,
    BootcampAttendanceLog,
    BootcampAttendanceSession,
    hash_token,
    parse_qr_payload,
)
from .models import Bootcamp, BootcampRegistration, User

SCAN_MESSAGES = {
    "marked": "Attendance marked successfully.",
    "already_marked": "Attendance already marked for this session.",
    "invalid": "QR code is invalid.",
    "wrong_bootcamp": "QR code belongs to another bootcamp.",
    "not_registered": "Participant does not have a registration for this bootcamp.",
    "not_eligible": "Registration does not qualify for attendance. Only approved registrations can be marked.",
    "session_closed": "This attendance session is closed and is not accepting scans.",
    "revoked": "This QR pass has been revoked. Ask the participant for their new pass.",
}


class AttendanceScanThrottle(UserRateThrottle):
    scope = "bootcamp_attendance_scan"
    rate = "120/minute"


# --------------------------------------------------------------------------- helpers


def is_attendance_admin(user):
    return user.is_staff or user.is_superuser


def require_bootcamp_manager(user, bootcamp):
    if user.role != User.Role.LEAD and not is_attendance_admin(user):
        raise PermissionDenied("Lead access is required to manage attendance.")
    if not is_attendance_admin(user) and bootcamp.created_by_id != user.id:
        raise PermissionDenied("You can only manage attendance for bootcamps you created.")


def managed_session(request, pk, lock=False):
    queryset = BootcampAttendanceSession.objects.select_related("bootcamp")
    if lock:
        queryset = queryset.select_for_update()
    session = get_object_or_404(queryset, pk=pk)
    require_bootcamp_manager(request.user, session.bootcamp)
    return session


def log_event(actor, bootcamp, action, session=None, registration=None, **details):
    BootcampAttendanceLog.objects.create(
        bootcamp=bootcamp, session=session, registration=registration,
        actor=actor, action=action, details=details,
    )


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
        "marked_at": record.marked_at,
        "marked_by": record.marked_by.full_name if record.marked_by else None,
        "updated_at": record.updated_at,
    }


def session_data(session):
    approved = BootcampRegistration.objects.filter(
        bootcamp_id=session.bootcamp_id, status=BootcampRegistration.Status.APPROVED
    )
    total = approved.count()
    present = session.records.filter(
        status=BootcampAttendance.Status.PRESENT, registration__in=approved
    ).count()
    return {
        "id": session.id,
        "bootcamp": session.bootcamp_id,
        "title": session.title,
        "session_date": session.session_date,
        "description": session.description,
        "status": session.status,
        "created_at": session.created_at,
        "closed_at": session.closed_at,
        "summary": {
            "total_registered": total,
            "present": present,
            "absent": total - present,
            "attendance_percentage": round(present * 100 / total, 1) if total else 0.0,
        },
    }


def note_presence(registration):
    """Keep the registration's overall attendance flag in step with session attendance."""
    if registration.attendance_status == BootcampRegistration.AttendanceStatus.NOT_MARKED:
        registration.attendance_status = BootcampRegistration.AttendanceStatus.PRESENT
        registration.save(update_fields=["attendance_status"])


def scan_response(result, http_status, session, registration=None, record=None):
    body = {"result": result, "detail": SCAN_MESSAGES[result], "session": session.id}
    if registration is not None:
        body["participant"] = participant_data(registration)
        body["bootcamp"] = {"id": session.bootcamp_id, "title": session.bootcamp.title}
    if record is not None:
        body["attendance"] = record_data(record)
    return Response(body, status=http_status)


class SessionWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=120)
    session_date = serializers.DateField()
    description = serializers.CharField(required=False, allow_blank=True, default="")
    status = serializers.ChoiceField(
        choices=BootcampAttendanceSession.Status.choices, required=False,
        default=BootcampAttendanceSession.Status.OPEN,
    )


# --------------------------------------------------------------------------- lead: sessions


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
        bootcamp = get_object_or_404(Bootcamp, pk=pk)
        require_bootcamp_manager(request.user, bootcamp)
        return Response([session_data(session) for session in bootcamp.attendance_sessions.all()])

    def post(self, request, pk):
        bootcamp = get_object_or_404(Bootcamp, pk=pk)
        require_bootcamp_manager(request.user, bootcamp)
        serializer = SessionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        session = BootcampAttendanceSession.objects.create(
            bootcamp=bootcamp,
            title=data["title"].strip(),
            session_date=data["session_date"],
            description=data["description"].strip(),
            status=data["status"],
            closed_at=timezone.now() if data["status"] == BootcampAttendanceSession.Status.CLOSED else None,
            created_by=request.user,
        )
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
            data = serializer.validated_data
            for field in ("title", "description"):
                if field in request.data and field in data:
                    setattr(session, field, data[field].strip())
            if "session_date" in request.data:
                session.session_date = data["session_date"]
            if "status" in request.data and data["status"] != session.status:
                session.status = data["status"]
                session.closed_at = (
                    timezone.now() if session.status == BootcampAttendanceSession.Status.CLOSED else None
                )
                log_event(
                    request.user, session.bootcamp,
                    "session_closed" if session.status == BootcampAttendanceSession.Status.CLOSED else "session_reopened",
                    session=session,
                )
            session.save()
        return Response(session_data(session))


# --------------------------------------------------------------------------- lead: marking


class AttendanceScanView(APIView):
    """Verify a scanned or uploaded QR pass and mark the participant present.

    Camera scans and decoded image uploads both arrive here; only `method` differs.
    """

    throttle_classes = [AttendanceScanThrottle]

    def post(self, request, pk):
        method = request.data.get("method", BootcampAttendance.Method.CAMERA)
        if method not in (BootcampAttendance.Method.CAMERA, BootcampAttendance.Method.UPLOAD):
            raise ValidationError({"method": "Use camera or upload."})
        with transaction.atomic():
            session = managed_session(request, pk, lock=True)
            if session.status != BootcampAttendanceSession.Status.OPEN:
                return scan_response("session_closed", status.HTTP_409_CONFLICT, session)

            token = parse_qr_payload(request.data.get("credential"))
            credential = None
            if token:
                credential = (
                    BootcampAttendanceCredential.objects
                    .select_related("registration__user", "registration__bootcamp")
                    .filter(token_hash=hash_token(token))
                    .first()
                )
            if credential is None:
                # Unknown and malformed tokens get the same answer, so guesses reveal nothing.
                return scan_response("invalid", status.HTTP_400_BAD_REQUEST, session)
            registration = credential.registration
            if registration.bootcamp_id != session.bootcamp_id:
                return scan_response("wrong_bootcamp", status.HTTP_400_BAD_REQUEST, session)
            if credential.status != BootcampAttendanceCredential.Status.ACTIVE:
                return scan_response("revoked", status.HTTP_400_BAD_REQUEST, session, registration)
            if registration.status != BootcampRegistration.Status.APPROVED:
                return scan_response("not_eligible", status.HTTP_400_BAD_REQUEST, session, registration)

            try:
                with transaction.atomic():
                    record = BootcampAttendance.objects.create(
                        session=session, registration=registration,
                        status=BootcampAttendance.Status.PRESENT,
                        method=method, marked_by=request.user,
                    )
            except IntegrityError:
                # One record per (session, registration) is enforced by the database, so a
                # repeated or simultaneous scan lands here instead of creating a duplicate.
                existing = BootcampAttendance.objects.select_related("marked_by").get(
                    session=session, registration=registration
                )
                return scan_response("already_marked", status.HTTP_409_CONFLICT, session, registration, existing)
            note_presence(registration)
            log_event(request.user, session.bootcamp, "marked", session=session, registration=registration, method=method)
        return scan_response("marked", status.HTTP_201_CREATED, session, registration, record)


class AttendanceManualView(APIView):
    """Mark a participant without their QR pass, or correct an existing record.

    Allowed on open and closed sessions. Changing an existing record requires a reason,
    and every change is written to BootcampAttendanceLog.
    """

    def post(self, request, pk):
        new_status = request.data.get("status", BootcampAttendance.Status.PRESENT)
        if new_status not in BootcampAttendance.Status.values:
            raise ValidationError({"status": "Use present or absent."})
        reason = str(request.data.get("reason", "")).strip()[:500]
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
                return scan_response("not_registered", status.HTTP_404_NOT_FOUND, session)
            if registration.status != BootcampRegistration.Status.APPROVED:
                return scan_response("not_eligible", status.HTTP_400_BAD_REQUEST, session, registration)

            record = (
                BootcampAttendance.objects.select_for_update().select_related("marked_by")
                .filter(session=session, registration=registration).first()
            )
            if record is None:
                try:
                    with transaction.atomic():
                        record = BootcampAttendance.objects.create(
                            session=session, registration=registration, status=new_status,
                            method=BootcampAttendance.Method.MANUAL, marked_by=request.user,
                        )
                except IntegrityError:
                    existing = BootcampAttendance.objects.select_related("marked_by").get(
                        session=session, registration=registration
                    )
                    return scan_response("already_marked", status.HTTP_409_CONFLICT, session, registration, existing)
                if new_status == BootcampAttendance.Status.PRESENT:
                    note_presence(registration)
                log_event(
                    request.user, session.bootcamp, "manual_marked", session=session,
                    registration=registration, status=new_status, reason=reason,
                )
                return scan_response("marked", status.HTTP_201_CREATED, session, registration, record)

            if record.status == new_status:
                return scan_response("already_marked", status.HTTP_409_CONFLICT, session, registration, record)
            if not reason:
                raise ValidationError({"reason": "Give a reason for correcting an existing attendance record."})
            previous = record.status
            record.status = new_status
            record.method = BootcampAttendance.Method.MANUAL
            record.marked_by = request.user
            record.save(update_fields=["status", "method", "marked_by", "updated_at"])
            if new_status == BootcampAttendance.Status.PRESENT:
                note_presence(registration)
            log_event(
                request.user, session.bootcamp, "corrected", session=session, registration=registration,
                from_status=previous, to_status=new_status, reason=reason,
            )
        body = scan_response("marked", status.HTTP_200_OK, session, registration, record).data
        body.update(result="corrected", detail="Attendance corrected.")
        return Response(body)


# --------------------------------------------------------------------------- lead: records


def session_rows(session):
    registrations = (
        BootcampRegistration.objects.filter(bootcamp_id=session.bootcamp_id)
        .exclude(status=BootcampRegistration.Status.REJECTED)
        .select_related("user", "attendance_credential")
        .order_by("student_name", "user__full_name", "id")
    )
    records = {
        record.registration_id: record
        for record in session.records.select_related("marked_by")
    }
    rows = []
    for registration in registrations:
        credential = getattr(registration, "attendance_credential", None)
        record = records.get(registration.id)
        row = participant_data(registration)
        row.update(
            email=registration.user.email,
            registration_status=registration.status,
            credential_status=credential.status if credential else "not_issued",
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


class AttendanceExportView(APIView):
    def get(self, request, pk):
        session = managed_session(request, pk)
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        filename = "attendance-bootcamp{}-session{}.csv".format(session.bootcamp_id, session.id)
        response["Content-Disposition"] = 'attachment; filename="{}"'.format(filename)
        writer = csv.writer(response)
        writer.writerow([
            "Bootcamp", "Session", "Session date", "Student name", "Username", "College ID",
            "Department", "Year", "Email", "Registration status", "Attendance", "Marked at",
            "Marked by", "Method",
        ])
        for row in session_rows(session):
            if row["registration_status"] != BootcampRegistration.Status.APPROVED:
                continue
            record = row["attendance"]
            present = bool(record) and record["status"] == BootcampAttendance.Status.PRESENT
            writer.writerow([csv_cell(value) for value in (
                session.bootcamp.title, session.title, session.session_date, row["name"],
                row["username"], row["college_id"], row["department"], row["year_of_study"],
                row["email"], row["registration_status"], "Present" if present else "Absent",
                timezone.localtime(record["marked_at"]).isoformat() if record else "",
                record["marked_by"] if record else "", record["method"] if record else "",
            )])
        log_event(request.user, session.bootcamp, "exported", session=session)
        return response


class AttendanceCredentialView(APIView):
    """Lead action on a participant's pass: regenerate (old QR stops working) or revoke."""

    def post(self, request, pk):
        action = request.data.get("action")
        if action not in ("regenerate", "revoke"):
            raise ValidationError({"action": "Use regenerate or revoke."})
        with transaction.atomic():
            registration = get_object_or_404(
                BootcampRegistration.objects.select_for_update().select_related("bootcamp"), pk=pk
            )
            require_bootcamp_manager(request.user, registration.bootcamp)
            credential = BootcampAttendanceCredential.objects.filter(registration=registration).first()
            if action == "revoke":
                if credential is None:
                    raise ValidationError({"detail": "This participant has no QR pass to revoke."})
                credential.status = BootcampAttendanceCredential.Status.REVOKED
                credential.revoked_at = timezone.now()
                credential.save()
            else:
                if registration.status != BootcampRegistration.Status.APPROVED:
                    raise ValidationError({"detail": "Only approved registrations can receive a QR pass."})
                if credential is None:
                    credential = BootcampAttendanceCredential(registration=registration)
                credential.rotate()
                credential.status = BootcampAttendanceCredential.Status.ACTIVE
                credential.revoked_at = None
                credential.save()
            log_event(request.user, registration.bootcamp, "credential_" + action + "d", registration=registration)
        return Response({"registration": registration.id, "credential_status": credential.status})


# --------------------------------------------------------------------------- student: pass


class AttendancePassView(APIView):
    """The student's own QR pass and attendance history for one registration."""

    def get(self, request, pk):
        if request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students have attendance passes.")
        registration = get_object_or_404(
            BootcampRegistration.objects.select_related("bootcamp"), pk=pk, user=request.user
        )
        body = {
            "registration": registration.id,
            "registration_status": registration.status,
            "participant_name": registration.student_name or request.user.full_name,
            "bootcamp": {
                "id": registration.bootcamp_id,
                "title": registration.bootcamp.title,
                "starts_at": registration.bootcamp.starts_at,
                "ends_at": registration.bootcamp.ends_at,
                "venue_or_mode": registration.bootcamp.venue_or_mode,
            },
            "available": False,
            "qr_payload": None,
            "credential_status": "not_issued",
            "issued_at": None,
            "history": [
                {
                    "session": record.session.title,
                    "session_date": record.session.session_date,
                    "status": record.status,
                    "marked_at": record.marked_at,
                }
                for record in registration.attendance_records.select_related("session")
            ],
        }
        if registration.status != BootcampRegistration.Status.APPROVED:
            body["reason"] = (
                "Your QR pass will be available once your registration is approved."
                if registration.status == BootcampRegistration.Status.PENDING
                else "This registration is not eligible for an attendance pass."
            )
            return Response(body)
        with transaction.atomic():
            credential = BootcampAttendanceCredential.issue_for(registration)
            if credential.status == BootcampAttendanceCredential.Status.ACTIVE and not credential.matches_current_key():
                # The attendance key changed: a pass redrawn now would not match the stored
                # hash, so issue a fresh token. (A pass already shown verified until now.)
                credential.rotate()
                credential.save()
        body["credential_status"] = credential.status
        if credential.status != BootcampAttendanceCredential.Status.ACTIVE:
            body["reason"] = "Your QR pass was revoked. Contact the bootcamp coordinator for a new one."
            return Response(body)
        body.update(available=True, qr_payload=credential.qr_payload, issued_at=credential.updated_at)
        return Response(body)
