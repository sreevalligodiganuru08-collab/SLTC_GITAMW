"""Tests for QR-code bootcamp attendance (attendance_models.py / attendance_views.py)."""

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .attendance_models import QR_PAYLOAD_PREFIX, hash_token
from .models import (
    Bootcamp,
    BootcampAttendance,
    BootcampAttendanceCredential,
    BootcampAttendanceLog,
    BootcampAttendanceSession,
    BootcampRegistration,
    User,
)


def make_user(username, role, **extra):
    user = User.objects.create_user(
        username=username, email="{}@example.com".format(username), password="SafePass!2026",
        full_name=username.title(), role=role, **extra,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def make_bootcamp(lead, title="QR Bootcamp"):
    now = timezone.now()
    return Bootcamp.objects.create(
        title=title, description="Attendance test", is_published=True, created_by=lead,
        starts_at=now - timedelta(hours=1), ends_at=now + timedelta(days=1),
    )


class AttendanceTestBase(TestCase):
    def setUp(self):
        self.lead, self.lead_client = make_user("ownerlead", User.Role.LEAD)
        self.other_lead, self.other_lead_client = make_user("otherlead", User.Role.LEAD)
        self.bootcamp = make_bootcamp(self.lead)
        self.student, self.student_client = make_user("qrstudent", User.Role.STUDENT)
        self.registration = self.register(self.student, self.bootcamp)
        self.session = self.create_session()

    def register(self, student, bootcamp, status=BootcampRegistration.Status.APPROVED):
        registration = BootcampRegistration.objects.create(
            user=student, bootcamp=bootcamp, student_name=student.full_name,
            college_id="ID-" + student.username, status=status,
        )
        if status == BootcampRegistration.Status.APPROVED:
            BootcampAttendanceCredential.issue_for(registration)
        return registration

    def create_session(self, client=None, bootcamp=None, title="Day 1", **extra):
        client = client or self.lead_client
        bootcamp = bootcamp or self.bootcamp
        response = client.post(
            "/api/bootcamps/{}/attendance-sessions/".format(bootcamp.pk),
            dict({"title": title, "session_date": date.today().isoformat()}, **extra), format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return BootcampAttendanceSession.objects.get(pk=response.data["id"])

    def payload(self, registration):
        return BootcampAttendanceCredential.objects.get(registration=registration).qr_payload

    def scan(self, credential, session=None, client=None, method="camera"):
        session = session or self.session
        client = client or self.lead_client
        return client.post(
            "/api/bootcamp-attendance-sessions/{}/scan/".format(session.pk),
            {"credential": credential, "method": method}, format="json",
        )


class CredentialTests(AttendanceTestBase):
    def test_credential_issued_when_lead_approves_registration(self):
        student, client = make_user("pendingstudent", User.Role.STUDENT)
        registration = self.register(student, self.bootcamp, status=BootcampRegistration.Status.PENDING)
        self.assertFalse(BootcampAttendanceCredential.objects.filter(registration=registration).exists())
        pending_pass = client.get("/api/bootcamp-registrations/{}/attendance-pass/".format(registration.pk))
        self.assertEqual(pending_pass.status_code, 200)
        self.assertFalse(pending_pass.data["available"])
        self.assertIsNone(pending_pass.data["qr_payload"])

        approved = self.lead_client.patch(
            "/api/bootcamp-registrations/{}/".format(registration.pk), {"status": "approved"}, format="json"
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertTrue(BootcampAttendanceCredential.objects.filter(registration=registration).exists())

        student_pass = client.get("/api/bootcamp-registrations/{}/attendance-pass/".format(registration.pk))
        self.assertTrue(student_pass.data["available"])
        self.assertEqual(student_pass.data["qr_payload"], self.payload(registration))
        self.assertEqual(student_pass.data["bootcamp"]["title"], self.bootcamp.title)
        self.assertEqual(student_pass.data["participant_name"], student.full_name)

    def test_credentials_are_unique_opaque_and_stored_only_as_hash(self):
        students = [make_user("unique{}".format(i), User.Role.STUDENT)[0] for i in range(5)]
        payloads = {self.payload(self.register(student, self.bootcamp)) for student in students}
        payloads.add(self.payload(self.registration))
        self.assertEqual(len(payloads), 6)

        credential = BootcampAttendanceCredential.objects.get(registration=self.registration)
        payload = credential.qr_payload
        token = payload[len(QR_PAYLOAD_PREFIX):]
        self.assertRegex(token, r"^[A-Za-z0-9_-]{43}$")  # 256-bit opaque value
        for private in (self.student.username, self.student.email, self.student.full_name, self.registration.college_id):
            self.assertNotIn(private.lower(), payload.lower())
        self.assertEqual(credential.token_hash, hash_token(token))
        self.assertNotIn(token, (credential.nonce, credential.token_hash))
        self.assertNotIn(token.encode(), str(list(BootcampAttendanceCredential.objects.values_list())).encode())

    def test_pass_is_private_to_the_registered_student(self):
        url = "/api/bootcamp-registrations/{}/attendance-pass/".format(self.registration.pk)
        _, intruder = make_user("intruder", User.Role.STUDENT)
        self.assertEqual(intruder.get(url).status_code, 404)
        self.assertEqual(self.lead_client.get(url).status_code, 403)

    def test_rejected_registration_has_no_pass(self):
        self.registration.status = BootcampRegistration.Status.REJECTED
        self.registration.save()
        response = self.student_client.get(
            "/api/bootcamp-registrations/{}/attendance-pass/".format(self.registration.pk)
        )
        self.assertFalse(response.data["available"])
        self.assertIsNone(response.data["qr_payload"])

    def test_pass_reissues_itself_when_attendance_key_changes(self):
        old_payload = self.payload(self.registration)
        url = "/api/bootcamp-registrations/{}/attendance-pass/".format(self.registration.pk)
        day_two = self.create_session(title="Day 2")
        with override_settings(SLTC_ATTENDANCE_QR_KEY="a-new-attendance-key"):
            # Verification only uses the stored hash, so a pass already shown keeps working...
            self.assertEqual(self.scan(old_payload).status_code, 201)
            # ...and the next time the student opens it, a pass valid under the new key is issued.
            new_payload = self.student_client.get(url).data["qr_payload"]
            self.assertNotEqual(new_payload, old_payload)
            self.assertEqual(self.scan(old_payload, session=day_two).data["result"], "invalid")
            self.assertEqual(self.scan(new_payload, session=day_two).status_code, 201)


class ScanTests(AttendanceTestBase):
    def test_owner_lead_marks_attendance(self):
        response = self.scan(self.payload(self.registration))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["result"], "marked")
        self.assertEqual(response.data["participant"]["name"], self.student.full_name)
        self.assertEqual(response.data["bootcamp"]["title"], self.bootcamp.title)
        self.assertIsNotNone(response.data["attendance"]["marked_at"])
        record = BootcampAttendance.objects.get()
        self.assertEqual((record.status, record.method, record.marked_by), ("present", "camera", self.lead))
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.attendance_status, "present")

    def test_upload_uses_the_same_verification(self):
        response = self.scan(self.payload(self.registration), method="upload")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(BootcampAttendance.objects.get().method, "upload")
        self.assertEqual(self.scan(self.payload(self.registration), method="manual").status_code, 400)

    def test_staff_account_may_scan_other_leads_bootcamp(self):
        _, admin_client = make_user("siteadmin", User.Role.LEAD, is_staff=True)
        self.assertEqual(self.scan(self.payload(self.registration), client=admin_client).status_code, 201)

    def test_unrelated_lead_and_student_are_refused(self):
        payload = self.payload(self.registration)
        self.assertEqual(self.scan(payload, client=self.other_lead_client).status_code, 403)
        self.assertEqual(self.scan(payload, client=self.student_client).status_code, 403)
        self.assertEqual(BootcampAttendance.objects.count(), 0)

    def test_invalid_codes_get_one_indistinguishable_answer(self):
        unknown = QR_PAYLOAD_PREFIX + "A" * 43
        answers = set()
        for credential in ("garbage", "", None, 12345, "https://example.com", unknown, unknown[:-1]):
            response = self.scan(credential)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["result"], "invalid")
            self.assertNotIn("participant", response.data)
            answers.add(response.data["detail"])
        self.assertEqual(len(answers), 1)

    def test_bare_token_without_prefix_is_accepted(self):
        token = self.payload(self.registration)[len(QR_PAYLOAD_PREFIX):]
        self.assertEqual(self.scan(token).status_code, 201)

    def test_code_from_another_bootcamp_is_refused(self):
        other_bootcamp = make_bootcamp(self.lead, title="Second bootcamp")
        stranger, _ = make_user("otherparticipant", User.Role.STUDENT)
        other_registration = self.register(stranger, other_bootcamp)
        response = self.scan(self.payload(other_registration))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["result"], "wrong_bootcamp")
        self.assertNotIn("participant", response.data)
        self.assertEqual(BootcampAttendance.objects.count(), 0)

    def test_rejected_and_unapproved_registrations_are_refused(self):
        for registration_status in ("rejected", "pending"):
            self.registration.status = registration_status
            self.registration.save()
            response = self.scan(self.payload(self.registration))
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["result"], "not_eligible")
        self.assertEqual(BootcampAttendance.objects.count(), 0)

    def test_duplicate_scan_returns_original_record(self):
        payload = self.payload(self.registration)
        first = self.scan(payload)
        second = self.scan(payload, method="upload")
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.data["result"], "already_marked")
        self.assertEqual(second.data["attendance"]["marked_at"], first.data["attendance"]["marked_at"])
        self.assertEqual(second.data["attendance"]["method"], "camera")
        self.assertEqual(BootcampAttendance.objects.count(), 1)

    def test_record_inserted_by_a_concurrent_request_is_reported_not_duplicated(self):
        # Simulates another device winning the race: the scan view does no pre-check,
        # so it relies on the unique constraint and must report the existing record.
        BootcampAttendance.objects.create(
            session=self.session, registration=self.registration, method="upload", marked_by=self.lead
        )
        response = self.scan(self.payload(self.registration))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["result"], "already_marked")
        self.assertEqual(BootcampAttendance.objects.count(), 1)

    def test_closed_session_refuses_scans_until_reopened(self):
        url = "/api/bootcamp-attendance-sessions/{}/".format(self.session.pk)
        closed = self.lead_client.patch(url, {"status": "closed"}, format="json")
        self.assertEqual(closed.status_code, 200)
        self.assertIsNotNone(closed.data["closed_at"])
        response = self.scan(self.payload(self.registration))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["result"], "session_closed")
        self.assertEqual(BootcampAttendance.objects.count(), 0)
        self.lead_client.patch(url, {"status": "open"}, format="json")
        self.assertEqual(self.scan(self.payload(self.registration)).status_code, 201)

    def test_revoked_and_regenerated_credentials(self):
        old_payload = self.payload(self.registration)
        url = "/api/bootcamp-registrations/{}/attendance-credential/".format(self.registration.pk)
        self.assertEqual(self.other_lead_client.post(url, {"action": "revoke"}, format="json").status_code, 403)
        self.assertEqual(self.student_client.post(url, {"action": "revoke"}, format="json").status_code, 403)

        self.assertEqual(self.lead_client.post(url, {"action": "revoke"}, format="json").status_code, 200)
        response = self.scan(old_payload)
        self.assertEqual(response.data["result"], "revoked")
        pass_view = self.student_client.get(
            "/api/bootcamp-registrations/{}/attendance-pass/".format(self.registration.pk)
        )
        self.assertFalse(pass_view.data["available"])
        self.assertEqual(pass_view.data["credential_status"], "revoked")

        self.assertEqual(self.lead_client.post(url, {"action": "regenerate"}, format="json").status_code, 200)
        new_payload = self.payload(self.registration)
        self.assertNotEqual(new_payload, old_payload)
        self.assertEqual(self.scan(old_payload).data["result"], "invalid")
        self.assertEqual(self.scan(new_payload).status_code, 201)
        self.assertEqual(
            list(BootcampAttendanceLog.objects.filter(registration=self.registration)
                 .order_by("id").values_list("action", flat=True)),
            ["credential_revoked", "credential_regenerated", "marked"],
        )

    def test_sessions_record_attendance_independently(self):
        day_two = self.create_session(title="Day 2")
        payload = self.payload(self.registration)
        self.assertEqual(self.scan(payload).status_code, 201)
        self.assertEqual(self.scan(payload, session=day_two).status_code, 201)
        self.assertEqual(BootcampAttendance.objects.filter(registration=self.registration).count(), 2)
        day_three = self.create_session(title="Day 3")
        rows = self.lead_client.get(
            "/api/bootcamp-attendance-sessions/{}/records/".format(day_three.pk)
        ).data["participants"]
        self.assertIsNone(rows[0]["attendance"])

    def test_session_management_is_limited_to_the_owner(self):
        url = "/api/bootcamps/{}/attendance-sessions/".format(self.bootcamp.pk)
        self.assertEqual(self.other_lead_client.get(url).status_code, 403)
        self.assertEqual(
            self.other_lead_client.post(url, {"title": "X", "session_date": "2026-12-20"}, format="json").status_code,
            403,
        )
        self.assertEqual(self.student_client.get(url).status_code, 403)
        detail = "/api/bootcamp-attendance-sessions/{}/".format(self.session.pk)
        self.assertEqual(self.other_lead_client.patch(detail, {"status": "closed"}, format="json").status_code, 403)
        self.assertEqual(self.other_lead_client.get(detail + "records/").status_code, 403)
        listed = self.other_lead_client.get("/api/bootcamp-attendance/bootcamps/")
        self.assertEqual(listed.data, [])
        own = self.lead_client.get("/api/bootcamp-attendance/bootcamps/").data
        self.assertEqual([(row["id"], row["approved_registrations"]) for row in own], [(self.bootcamp.pk, 1)])


class ManualAndReportingTests(AttendanceTestBase):
    def manual(self, registration, client=None, session=None, **data):
        session = session or self.session
        return (client or self.lead_client).post(
            "/api/bootcamp-attendance-sessions/{}/manual/".format(session.pk),
            dict({"registration": registration.pk}, **data), format="json",
        )

    def test_manual_marking_and_audited_correction(self):
        self.assertEqual(self.manual(self.registration, client=self.other_lead_client).status_code, 403)
        self.assertEqual(self.manual(self.registration, client=self.student_client).status_code, 403)

        marked = self.manual(self.registration, status="present")
        self.assertEqual(marked.status_code, 201, marked.data)
        self.assertEqual(marked.data["attendance"]["method"], "manual")
        self.assertEqual(self.manual(self.registration, status="present").status_code, 409)
        self.assertEqual(self.scan(self.payload(self.registration)).status_code, 409)

        no_reason = self.manual(self.registration, status="absent")
        self.assertEqual(no_reason.status_code, 400)
        corrected = self.manual(self.registration, status="absent", reason="Scanned the wrong pass")
        self.assertEqual(corrected.status_code, 200, corrected.data)
        self.assertEqual(corrected.data["result"], "corrected")
        record = BootcampAttendance.objects.get()
        self.assertEqual(record.status, "absent")
        log = BootcampAttendanceLog.objects.get(action="corrected")
        self.assertEqual(log.actor, self.lead)
        self.assertEqual(log.details, {"from_status": "present", "to_status": "absent", "reason": "Scanned the wrong pass"})
        self.assertEqual(BootcampAttendance.objects.count(), 1)

    def test_manual_marking_validates_registration(self):
        other_bootcamp = make_bootcamp(self.lead, title="Elsewhere")
        stranger, _ = make_user("elsewhere", User.Role.STUDENT)
        foreign = self.register(stranger, other_bootcamp)
        response = self.manual(foreign)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data["result"], "not_registered")
        pending_student, _ = make_user("pendingone", User.Role.STUDENT)
        pending = self.register(pending_student, self.bootcamp, status="pending")
        self.assertEqual(self.manual(pending).data["result"], "not_eligible")
        bad_id = self.lead_client.post(
            "/api/bootcamp-attendance-sessions/{}/manual/".format(self.session.pk),
            {"registration": "abc"}, format="json",
        )
        self.assertEqual(bad_id.status_code, 400)
        self.assertEqual(self.manual(self.registration, status="late").status_code, 400)

    def test_summary_counts_only_approved_participants(self):
        students = [make_user("summary{}".format(i), User.Role.STUDENT)[0] for i in range(3)]
        approved = [self.register(student, self.bootcamp) for student in students[:2]]
        self.register(students[2], self.bootcamp, status="pending")
        self.scan(self.payload(self.registration))
        self.scan(self.payload(approved[0]))
        self.manual(approved[1], status="absent")
        data = self.lead_client.get("/api/bootcamp-attendance-sessions/{}/records/".format(self.session.pk)).data
        self.assertEqual(
            data["session"]["summary"],
            {"total_registered": 3, "present": 2, "absent": 1, "attendance_percentage": 66.7},
        )
        self.assertEqual(len(data["participants"]), 4)  # pending participant listed, but not counted

    def test_csv_export_is_owner_only_and_safe(self):
        hostile, _ = make_user("hostile", User.Role.STUDENT)
        hostile_registration = self.register(hostile, self.bootcamp)
        hostile_registration.student_name = "=HYPERLINK(\"http://evil\")"
        hostile_registration.save()
        self.scan(self.payload(self.registration))
        url = "/api/bootcamp-attendance-sessions/{}/export/".format(self.session.pk)
        self.assertEqual(self.other_lead_client.get(url).status_code, 403)
        self.assertEqual(self.student_client.get(url).status_code, 403)

        response = self.lead_client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/csv"))
        self.assertIn("attachment;", response["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8"))))
        self.assertEqual(rows[0][3], "Student name")
        by_name = {row[3]: row for row in rows[1:]}
        self.assertEqual(by_name[self.student.full_name][10], "Present")
        self.assertEqual(by_name[self.student.full_name][13], "camera")
        self.assertEqual(by_name["'=HYPERLINK(\"http://evil\")"][10], "Absent")

    def test_student_sees_own_attendance_history(self):
        self.scan(self.payload(self.registration))
        history = self.student_client.get(
            "/api/bootcamp-registrations/{}/attendance-pass/".format(self.registration.pk)
        ).data["history"]
        self.assertEqual([(row["session"], row["status"]) for row in history], [("Day 1", "present")])


@skipUnless(connection.vendor == "mysql", "Configure an isolated MySQL test database to run InnoDB contention tests.")
class MySQLConcurrentScanTests(TransactionTestCase):
    reset_sequences = True

    def test_two_devices_scanning_the_same_pass_create_one_record(self):
        lead, _ = make_user("racelead", User.Role.LEAD)
        student, _ = make_user("racestudent", User.Role.STUDENT)
        bootcamp = make_bootcamp(lead)
        registration = BootcampRegistration.objects.create(user=student, bootcamp=bootcamp, status="approved")
        payload = BootcampAttendanceCredential.issue_for(registration).qr_payload
        session = BootcampAttendanceSession.objects.create(
            bootcamp=bootcamp, title="Race", session_date=date.today(), created_by=lead
        )
        barrier = Barrier(2)

        def scan(_):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user=User.objects.get(pk=lead.pk))
                barrier.wait(timeout=10)
                return client.post(
                    "/api/bootcamp-attendance-sessions/{}/scan/".format(session.pk),
                    {"credential": payload}, format="json",
                ).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = sorted(pool.map(scan, range(2)))
        self.assertEqual(codes, [201, 409])
        self.assertEqual(BootcampAttendance.objects.count(), 1)
