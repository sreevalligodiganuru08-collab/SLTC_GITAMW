"""Tests for QR-code bootcamp attendance (attendance_models.py / attendance_views.py):
session QR and join code, the session quiz, single-use personal passes, the one
verification service, the lead's records and dashboard, and certificate eligibility."""

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier
from unittest import mock, skipUnless

from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .attendance_models import PASS_PAYLOAD_PREFIX, hash_token, parse_pass_payload
from .models import (
    Bootcamp,
    BootcampAttendance,
    BootcampAttendanceLog,
    BootcampAttendanceSession,
    BootcampQuizAttempt,
    BootcampRegistration,
    BootcampSessionPass,
    Certificate,
    User,
)

QUIZ = [
    {"kind": "mcq", "text": "Which tag makes a link?", "options": ["<a>", "<p>", "<div>"], "correct_answer": 0},
    {"kind": "true_false", "text": "CSS styles pages.", "correct_answer": True},
    {"kind": "short_answer", "text": "Language of the web?", "correct_answer": ["JavaScript", "JS"]},
]


def make_user(username, role, **extra):
    user = User.objects.create_user(
        username=username, email="{}@example.com".format(username), password="SafePass!2026",
        full_name=username.title(), role=role, **extra,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def make_bootcamp(lead, title="QR Bootcamp", **extra):
    now = timezone.now()
    return Bootcamp.objects.create(
        title=title, description="Attendance test", is_published=True, created_by=lead,
        starts_at=now - timedelta(hours=1), ends_at=now + timedelta(days=1), **extra,
    )


class AttendanceTestBase(TestCase):
    def setUp(self):
        self.lead, self.lead_client = make_user("ownerlead", User.Role.LEAD)
        self.other_lead, self.other_lead_client = make_user("otherlead", User.Role.LEAD)
        self.bootcamp = make_bootcamp(self.lead, certificate_available=True)
        self.student, self.student_client = make_user("qrstudent", User.Role.STUDENT)
        self.registration = self.register(self.student, self.bootcamp)
        self.session = self.create_session()

    def register(self, student, bootcamp, status=BootcampRegistration.Status.APPROVED):
        return BootcampRegistration.objects.create(
            user=student, bootcamp=bootcamp, student_name=student.full_name,
            college_id="ID-" + student.username, department="CSE", status=status,
        )

    def create_session(self, client=None, bootcamp=None, title="Day 1", **extra):
        client = client or self.lead_client
        bootcamp = bootcamp or self.bootcamp
        response = client.post(
            "/api/bootcamps/{}/attendance-sessions/".format(bootcamp.pk),
            dict({"title": title, "session_date": date.today().isoformat()}, **extra), format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return BootcampAttendanceSession.objects.get(pk=response.data["id"])

    def join(self, client=None, session=None, code=None, method="code"):
        session = session or self.session
        client = client or self.student_client
        return client.post(
            "/api/bootcamp-attendance/join/", {"code": code or session.join_code, "method": method}, format="json"
        )

    def pass_payload(self, client=None, session=None):
        session = session or self.session
        client = client or self.student_client
        return client.get("/api/bootcamp-attendance-sessions/{}/me/".format(session.pk)).data["pass"]["qr_payload"]

    def scan(self, credential, session=None, client=None, method="camera"):
        session = session or self.session
        client = client or self.lead_client
        return client.post(
            "/api/bootcamp-attendance-sessions/{}/scan/".format(session.pk),
            {"credential": credential, "method": method}, format="json",
        )

    def set_quiz(self, session=None, **settings):
        session = session or self.session
        url = "/api/bootcamp-attendance-sessions/{}/".format(session.pk)
        saved = self.lead_client.put(url + "quiz/", {"questions": QUIZ}, format="json")
        self.assertEqual(saved.status_code, 200, saved.data)
        updated = self.lead_client.patch(url, dict({"quiz_status": "published", "quiz_required": True}, **settings), format="json")
        self.assertEqual(updated.status_code, 200, updated.data)
        session.refresh_from_db()
        return saved.data["questions"]


class SessionQrAndJoinTests(AttendanceTestBase):
    def test_session_has_a_join_code_and_window_visible_only_to_its_lead(self):
        body = self.lead_client.get("/api/bootcamp-attendance-sessions/{}/".format(self.session.pk)).data
        self.assertEqual(len(body["join_code"]), 8)
        self.assertTrue(body["accepting_joins"])
        self.assertIsNotNone(body["join_expires_at"])
        self.assertEqual(self.other_lead_client.get("/api/bootcamp-attendance-sessions/{}/".format(self.session.pk)).status_code, 403)
        self.assertEqual(self.student_client.get("/api/bootcamp-attendance-sessions/{}/".format(self.session.pk)).status_code, 403)

    def test_student_joins_by_code_link_or_scan_and_gets_a_pass(self):
        joined = self.join(code=" {}-{} ".format(self.session.join_code[:4], self.session.join_code[4:].lower()))
        self.assertEqual(joined.status_code, 201, joined.data)
        self.assertEqual(joined.data["pass"]["status"], "ready")
        payload = joined.data["pass"]["qr_payload"]
        self.assertTrue(payload.startswith(PASS_PAYLOAD_PREFIX))
        # The pass carries only an opaque token: nothing that names the student or bootcamp.
        token = payload[len(PASS_PAYLOAD_PREFIX):]
        for value in (self.student.username, "qrstudent"):
            self.assertNotIn(value, token)
        # Ids are one or two digits here, which a random token may contain by chance,
        # so check the token is not built from them rather than searching for the digits.
        for value in (str(self.registration.pk), str(self.bootcamp.pk)):
            self.assertNotEqual(token, value)
            self.assertFalse(token.startswith(value + ":") or token.endswith(":" + value))
        self.assertGreaterEqual(len(token), 32)
        stored = BootcampSessionPass.objects.get(registration=self.registration)
        self.assertEqual(stored.token_hash, hash_token(parse_pass_payload(payload)))
        again = self.join(code="https://portal.example/?bootcamp_join={}".format(self.session.join_code), method="link")
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.data["result"], "already_joined")
        self.assertEqual(BootcampSessionPass.objects.count(), 1)

    def test_join_is_refused_for_bad_codes_outsiders_and_unapproved_students(self):
        self.assertEqual(self.join(code="NOTACODE").status_code, 404)
        blank = self.student_client.post("/api/bootcamp-attendance/join/", {"code": ""}, format="json")
        self.assertEqual(blank.status_code, 404)
        outsider, outsider_client = make_user("outsider", User.Role.STUDENT)
        self.assertEqual(self.join(client=outsider_client).data["result"], "not_registered")
        pending, pending_client = make_user("pendingstudent", User.Role.STUDENT)
        self.register(pending, self.bootcamp, BootcampRegistration.Status.PENDING)
        self.assertEqual(self.join(client=pending_client).data["result"], "not_approved")
        self.assertEqual(self.join(client=self.lead_client).status_code, 403)

    def test_join_respects_expiry_deactivation_closing_and_new_codes(self):
        BootcampAttendanceSession.objects.filter(pk=self.session.pk).update(join_expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.join().data["result"], "expired")
        url = "/api/bootcamp-attendance-sessions/{}/".format(self.session.pk)
        old_code = self.session.join_code
        renewed = self.lead_client.post(url + "new-code/", {"qr_validity_minutes": 5}, format="json")
        self.assertEqual(renewed.status_code, 200)
        self.assertNotEqual(renewed.data["join_code"], old_code)
        self.assertEqual(self.join(code=old_code).status_code, 404)
        self.lead_client.patch(url, {"join_active": False}, format="json")
        self.assertEqual(self.join(code=renewed.data["join_code"]).data["result"], "inactive")
        self.lead_client.patch(url, {"join_active": True, "status": "closed"}, format="json")
        self.assertEqual(self.join(code=renewed.data["join_code"]).data["result"], "closed")
        self.assertEqual(self.other_lead_client.post(url + "new-code/", {}, format="json").status_code, 403)


class QuizTests(AttendanceTestBase):
    def answers(self, questions, right=True):
        values = {"mcq": 0 if right else 2, "true_false": right, "short_answer": " javascript " if right else "python"}
        return {str(q["id"]): values[q["kind"]] for q in questions}

    def test_lead_question_validation(self):
        url = "/api/bootcamp-attendance-sessions/{}/quiz/".format(self.session.pk)
        for bad in (
            [{"kind": "mcq", "text": "Q", "options": ["only"], "correct_answer": 0}],
            [{"kind": "mcq", "text": "Q", "options": ["a", "b"], "correct_answer": 5}],
            [{"kind": "true_false", "text": "Q", "correct_answer": "yes"}],
            [{"kind": "short_answer", "text": "Q", "correct_answer": []}],
            [{"kind": "essay", "text": "Q"}],
        ):
            self.assertEqual(self.lead_client.put(url, {"questions": bad}, format="json").status_code, 400, bad)
        self.assertEqual(self.other_lead_client.put(url, {"questions": QUIZ}, format="json").status_code, 403)
        publish_empty = self.lead_client.patch(
            "/api/bootcamp-attendance-sessions/{}/".format(self.session.pk), {"quiz_status": "published"}, format="json"
        )
        self.assertEqual(publish_empty.status_code, 400)

    def test_mandatory_quiz_gates_the_pass_and_hides_answers(self):
        self.set_quiz(quiz_pass_mark=100)
        joined = self.join()
        self.assertEqual(joined.data["pass"]["status"], "awaiting_quiz")
        self.assertIsNone(joined.data["pass"]["qr_payload"])
        started = self.student_client.post("/api/bootcamp-attendance-sessions/{}/quiz/start/".format(self.session.pk))
        self.assertEqual(started.status_code, 201, started.data)
        questions = started.data["quiz"]["active_attempt"]["questions"]
        self.assertEqual(len(questions), 3)
        self.assertNotIn("correct_answer", str(questions))
        submitted = self.student_client.post(
            "/api/bootcamp-attendance-sessions/{}/quiz/submit/".format(self.session.pk),
            {"answers": self.answers(questions)}, format="json",
        )
        self.assertEqual(submitted.status_code, 200, submitted.data)
        self.assertEqual(submitted.data["result"]["percentage"], 100.0)
        self.assertTrue(submitted.data["result"]["passed"])
        self.assertEqual(submitted.data["pass"]["status"], "ready")
        self.assertTrue(submitted.data["pass"]["qr_payload"].startswith(PASS_PAYLOAD_PREFIX))
        # Questions are locked once anyone has attempted the quiz.
        locked = self.lead_client.put("/api/bootcamp-attendance-sessions/{}/quiz/".format(self.session.pk), {"questions": QUIZ}, format="json")
        self.assertEqual(locked.status_code, 400)

    def test_quiz_requires_joining_and_failing_uses_up_attempts(self):
        self.set_quiz(quiz_max_attempts=1, quiz_question_count=2)
        start_url = "/api/bootcamp-attendance-sessions/{}/quiz/start/".format(self.session.pk)
        self.assertEqual(self.student_client.post(start_url).status_code, 400)  # not joined yet
        self.join()
        questions = self.student_client.post(start_url).data["quiz"]["active_attempt"]["questions"]
        self.assertEqual(len(questions), 2)
        failed = self.student_client.post(
            "/api/bootcamp-attendance-sessions/{}/quiz/submit/".format(self.session.pk),
            {"answers": self.answers(questions, right=False)}, format="json",
        )
        self.assertFalse(failed.data["result"]["passed"])
        self.assertEqual(failed.data["pass"]["status"], "awaiting_quiz")
        self.assertEqual(self.student_client.post(start_url).status_code, 400)  # out of attempts

    def test_server_deadline_is_enforced(self):
        self.set_quiz()
        self.join()
        start_url = "/api/bootcamp-attendance-sessions/{}/quiz/start/".format(self.session.pk)
        questions = self.student_client.post(start_url).data["quiz"]["active_attempt"]["questions"]
        attempt = BootcampQuizAttempt.objects.get()
        later = attempt.deadline + timedelta(minutes=2)
        with mock.patch("sltc_portal.attendance_views.timezone.now", return_value=later):
            late = self.student_client.post(
                "/api/bootcamp-attendance-sessions/{}/quiz/submit/".format(self.session.pk),
                {"answers": self.answers(questions)}, format="json",
            )
        self.assertEqual(late.status_code, 200)
        self.assertTrue(late.data["result"]["late"])
        self.assertFalse(late.data["result"]["passed"])
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, "expired")
        self.assertEqual(attempt.score, 0)

    def test_overdue_attempt_left_open_is_expired_on_next_visit(self):
        self.set_quiz(quiz_max_attempts=2)
        self.join()
        self.student_client.post("/api/bootcamp-attendance-sessions/{}/quiz/start/".format(self.session.pk))
        BootcampQuizAttempt.objects.update(deadline=timezone.now() - timedelta(minutes=5))
        state = self.student_client.get("/api/bootcamp-attendance-sessions/{}/me/".format(self.session.pk)).data
        self.assertIsNone(state["quiz"]["active_attempt"])
        self.assertTrue(state["quiz"]["can_start"])  # second attempt still available
        self.assertEqual(BootcampQuizAttempt.objects.get().status, "expired")

    def test_quiz_closed_by_attempt_period(self):
        self.set_quiz(quiz_closes_at=(timezone.now() + timedelta(minutes=1)).isoformat())
        BootcampAttendanceSession.objects.filter(pk=self.session.pk).update(quiz_closes_at=timezone.now() - timedelta(seconds=1))
        self.join()
        response = self.student_client.post("/api/bootcamp-attendance-sessions/{}/quiz/start/".format(self.session.pk))
        self.assertEqual(response.status_code, 400)
        self.assertIn("not open", response.data["detail"])


class VerificationTests(AttendanceTestBase):
    def test_lead_scan_marks_once_and_the_pass_is_single_use(self):
        payload = self.join().data["pass"]["qr_payload"]
        first = self.scan(payload)
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["participant"]["registration_id"], self.registration.pk)
        record = BootcampAttendance.objects.get()
        self.assertEqual((record.method, record.marked_by_id), ("camera", self.lead.pk))
        self.assertEqual(BootcampSessionPass.objects.get().status, "used")
        again = self.scan(payload, method="upload")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.data["result"], "already_marked")
        self.assertEqual(BootcampAttendance.objects.count(), 1)
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.attendance_status, "present")

    def test_forged_wrong_session_wrong_bootcamp_and_expired_passes_are_refused(self):
        payload = self.join().data["pass"]["qr_payload"]
        self.assertEqual(self.scan(PASS_PAYLOAD_PREFIX + "A" * 43).data["result"], "invalid")
        self.assertEqual(self.scan("not a pass").data["result"], "invalid")
        self.assertEqual(self.scan(payload.replace(PASS_PAYLOAD_PREFIX, "SLTCBC1:")).data["result"], "invalid")
        day2 = self.create_session(title="Day 2")
        self.assertEqual(self.scan(payload, session=day2).data["result"], "wrong_session")
        other_bootcamp = make_bootcamp(self.lead, title="Other")
        other_session = self.create_session(bootcamp=other_bootcamp)
        self.assertEqual(self.scan(payload, session=other_session).data["result"], "wrong_bootcamp")
        BootcampSessionPass.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.scan(payload).data["result"], "expired")
        self.assertEqual(BootcampAttendance.objects.count(), 0)

    def test_incomplete_quiz_and_unrelated_verifiers_are_refused(self):
        self.set_quiz()
        self.join()
        stored = BootcampSessionPass.objects.get()
        self.assertIsNone(stored.token_hash)  # no pass exists to verify until the quiz is passed
        # A ready pass verified by another lead or a student through the lead endpoint.
        BootcampAttendanceSession.objects.filter(pk=self.session.pk).update(quiz_required=False)
        stored.issue(); stored.save()
        payload = stored.qr_payload
        self.assertEqual(self.scan(payload, client=self.other_lead_client).status_code, 403)
        self.assertEqual(self.scan(payload, client=self.student_client).status_code, 403)
        # A pass back in awaiting state (e.g. reissued) is reported as incomplete.
        BootcampSessionPass.objects.update(status="awaiting_quiz")
        self.assertEqual(self.scan(payload).data["result"], "incomplete")

    def test_student_upload_uses_the_same_service_and_is_bound_to_the_student(self):
        payload = self.join().data["pass"]["qr_payload"]
        friend, friend_client = make_user("friend", User.Role.STUDENT)
        self.register(friend, self.bootcamp)
        self.join(client=friend_client)
        url = "/api/bootcamp-attendance-sessions/{}/verify-my-pass/".format(self.session.pk)
        stolen = friend_client.post(url, {"credential": payload}, format="json")
        self.assertEqual(stolen.data["result"], "wrong_student")
        BootcampAttendanceSession.objects.filter(pk=self.session.pk).update(allow_student_upload=False)
        self.assertEqual(self.student_client.post(url, {"credential": payload}, format="json").data["result"], "upload_disabled")
        BootcampAttendanceSession.objects.filter(pk=self.session.pk).update(allow_student_upload=True)
        own = self.student_client.post(url, {"credential": payload}, format="json")
        self.assertEqual(own.status_code, 201, own.data)
        self.assertEqual(own.data["state"]["attendance"]["method"], "student_upload")
        self.assertIsNone(BootcampAttendance.objects.get().marked_by_id)

    def test_closed_session_refuses_verification(self):
        payload = self.join().data["pass"]["qr_payload"]
        self.lead_client.patch("/api/bootcamp-attendance-sessions/{}/".format(self.session.pk), {"status": "closed"}, format="json")
        self.assertEqual(self.scan(payload).data["result"], "session_closed")


class ManualAndReportingTests(AttendanceTestBase):
    def manual(self, registration, status="present", reason="Phone battery died", client=None):
        return (client or self.lead_client).post(
            "/api/bootcamp-attendance-sessions/{}/manual/".format(self.session.pk),
            {"registration": registration.pk, "status": status, "reason": reason}, format="json",
        )

    def test_manual_marking_always_needs_a_reason_and_is_audited(self):
        self.assertEqual(self.manual(self.registration, reason="").status_code, 400)
        self.assertEqual(self.manual(self.registration).status_code, 201)
        self.assertEqual(self.manual(self.registration).status_code, 409)
        corrected = self.manual(self.registration, status="absent", reason="Left after ten minutes")
        self.assertEqual(corrected.data["result"], "corrected")
        record = BootcampAttendance.objects.get()
        self.assertEqual((record.status, record.reason), ("absent", "Left after ten minutes"))
        actions = list(BootcampAttendanceLog.objects.order_by("id").values_list("action", flat=True))
        self.assertIn("manual_marked", actions)
        self.assertIn("corrected", actions)
        log = self.lead_client.get("/api/bootcamps/{}/attendance-log/".format(self.bootcamp.pk)).data
        self.assertEqual(log[0]["details"]["reason"], "Left after ten minutes")
        self.assertEqual(self.manual(self.registration, client=self.other_lead_client).status_code, 403)

    def test_dashboard_summary_and_lists(self):
        second, second_client = make_user("second", User.Role.STUDENT)
        self.register(second, self.bootcamp)
        pending, _ = make_user("pending", User.Role.STUDENT)
        self.register(pending, self.bootcamp, BootcampRegistration.Status.PENDING)
        self.scan(self.join().data["pass"]["qr_payload"])
        body = self.lead_client.get("/api/bootcamps/{}/attendance-dashboard/".format(self.bootcamp.pk)).data
        self.assertEqual(body["summary"]["registered"], 2)
        self.assertEqual(body["summary"]["attended"], 1)
        self.assertEqual(body["summary"]["absent"], 1)
        self.assertEqual(body["summary"]["attendance_percentage"], 50.0)
        self.assertEqual(body["pending_registrations"], 1)
        rows = {row["username"]: row for row in body["participants"]}
        self.assertEqual(rows["qrstudent"]["sessions"][str(self.session.pk)], "present")
        self.assertEqual(rows["second"]["sessions"][str(self.session.pk)], "not_marked")
        self.assertEqual(self.other_lead_client.get("/api/bootcamps/{}/attendance-dashboard/".format(self.bootcamp.pk)).status_code, 403)

    def test_csv_exports_are_owner_only_and_formula_safe(self):
        BootcampRegistration.objects.filter(pk=self.registration.pk).update(student_name="=HYPERLINK(1)")
        self.scan(self.join().data["pass"]["qr_payload"])
        for url in ("/api/bootcamp-attendance-sessions/{}/export/".format(self.session.pk),
                    "/api/bootcamps/{}/attendance-export/".format(self.bootcamp.pk)):
            self.assertEqual(self.other_lead_client.get(url).status_code, 403)
            response = self.lead_client.get(url)
            self.assertEqual(response.status_code, 200)
            rows = list(csv.reader(io.StringIO(response.content.decode("utf-8"))))
            self.assertIn("'=HYPERLINK(1)", rows[1])
            self.assertIn("Present", rows[1])

    def test_student_sees_only_their_own_sessions(self):
        self.join()
        mine = self.student_client.get("/api/bootcamp-attendance/my-sessions/").data
        self.assertEqual([row["session"]["id"] for row in mine], [self.session.pk])
        self.assertNotIn("join_code", mine[0]["session"])
        outsider, outsider_client = make_user("outsider", User.Role.STUDENT)
        self.assertEqual(outsider_client.get("/api/bootcamp-attendance-sessions/{}/me/".format(self.session.pk)).status_code, 403)
        self.assertEqual(outsider_client.get("/api/bootcamp-attendance/my-sessions/").data, [])


class CertificateEligibilityTests(AttendanceTestBase):
    def certificate_payload(self, user_ids):
        return {
            "bootcamp_id": self.bootcamp.pk, "certificate_type": "Participation", "event_name": "x",
            "title": "Certificate of Participation",
            "recipients": [{"user_id": uid, "name": "Name {}".format(uid)} for uid in user_ids],
        }

    def test_eligibility_comes_from_verified_attendance_with_reasons(self):
        second, second_client = make_user("second", User.Role.STUDENT)
        second_registration = self.register(second, self.bootcamp)
        day2 = self.create_session(title="Day 2")
        self.create_session(title="Optional", counts_for_certificate=False)
        self.scan(self.join().data["pass"]["qr_payload"])
        self.scan(self.join(session=day2).data["pass"]["qr_payload"], session=day2)
        self.scan(self.join(client=second_client).data["pass"]["qr_payload"])
        url = "/api/bootcamps/{}/certificate-eligibility/".format(self.bootcamp.pk)
        body = self.lead_client.get(url).data
        self.assertEqual(body["required_sessions"], 2)
        self.assertEqual([row["username"] for row in body["eligible"]], ["qrstudent"])
        self.assertIn("1 of the 2", body["ineligible"][0]["reason"])
        second_registration.refresh_from_db()
        self.assertFalse(second_registration.certificate_eligible)
        relaxed = self.lead_client.patch(url, {"min_sessions_for_certificate": 1}, format="json").data
        self.assertEqual(sorted(row["username"] for row in relaxed["eligible"]), ["qrstudent", "second"])
        self.assertEqual(self.other_lead_client.get(url).status_code, 403)

    def test_certificates_only_for_eligible_students_and_never_duplicated(self):
        second, _ = make_user("second", User.Role.STUDENT)
        self.register(second, self.bootcamp)
        self.scan(self.join().data["pass"]["qr_payload"])
        refused = self.lead_client.post("/api/certificates/", self.certificate_payload([self.student.pk, second.pk]), format="json")
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(Certificate.objects.count(), 0)
        created = self.lead_client.post("/api/certificates/", self.certificate_payload([self.student.pk]), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        certificate = Certificate.objects.get()
        self.assertEqual((certificate.bootcamp_id, certificate.event_name), (self.bootcamp.pk, self.bootcamp.title))
        repeat = self.lead_client.post("/api/certificates/", self.certificate_payload([self.student.pk]), format="json")
        self.assertEqual(repeat.data, [])
        self.assertEqual(Certificate.objects.count(), 1)
        other = self.other_lead_client.post("/api/certificates/", self.certificate_payload([self.student.pk]), format="json")
        self.assertEqual(other.status_code, 400)
        Bootcamp.objects.filter(pk=self.bootcamp.pk).update(certificate_available=False)
        self.assertEqual(self.lead_client.post("/api/certificates/", self.certificate_payload([self.student.pk]), format="json").status_code, 400)

    def test_registration_eligibility_cannot_be_set_by_hand(self):
        response = self.lead_client.patch(
            "/api/bootcamp-registrations/{}/".format(self.registration.pk), {"certificate_eligible": True}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.registration.refresh_from_db()
        self.assertFalse(self.registration.certificate_eligible)


class BootcampEditSafetyTests(AttendanceTestBase):
    def test_edits_keep_history_safe(self):
        url = "/api/bootcamps/{}/".format(self.bootcamp.pk)
        self.assertEqual(self.lead_client.patch(url, {"title": "Renamed"}, format="json").status_code, 200)
        self.assertEqual(self.lead_client.patch(url, {"max_participants": 0}, format="json").status_code, 200)
        second, _ = make_user("second", User.Role.STUDENT)
        self.register(second, self.bootcamp)
        self.assertEqual(self.lead_client.patch(url, {"max_participants": 1}, format="json").status_code, 400)
        self.assertEqual(self.lead_client.patch(url, {"is_published": False}, format="json").status_code, 400)
        self.assertEqual(self.lead_client.delete(url).status_code, 400)
        past = timezone.now() - timedelta(days=3)
        Bootcamp.objects.filter(pk=self.bootcamp.pk).update(starts_at=past - timedelta(days=1), ends_at=past)
        moved = self.lead_client.patch(url, {"ends_at": timezone.now().isoformat()}, format="json")
        self.assertEqual(moved.status_code, 400)
        self.assertEqual(BootcampRegistration.objects.filter(bootcamp=self.bootcamp).count(), 2)
        self.assertEqual(self.student_client.patch(url, {"title": "x"}, format="json").status_code, 403)

    def test_unregistered_bootcamp_can_be_deleted(self):
        empty = make_bootcamp(self.lead, title="Empty")
        self.assertEqual(self.lead_client.delete("/api/bootcamps/{}/".format(empty.pk)).status_code, 204)


@skipUnless(connection.vendor == "mysql", "Configure an isolated MySQL test database to run InnoDB contention tests.")
class MySQLConcurrentScanTests(TransactionTestCase):
    reset_sequences = True

    def test_two_devices_verifying_the_same_pass_create_one_record(self):
        lead, _ = make_user("racelead", User.Role.LEAD)
        student, _ = make_user("racestudent", User.Role.STUDENT)
        bootcamp = make_bootcamp(lead)
        registration = BootcampRegistration.objects.create(user=student, bootcamp=bootcamp, status="approved")
        session = BootcampAttendanceSession.objects.create(
            bootcamp=bootcamp, title="Race", session_date=date.today(), created_by=lead, join_code="RACECODE",
        )
        session_pass = BootcampSessionPass(session=session, registration=registration)
        session_pass.issue()
        session_pass.save()
        payload = session_pass.qr_payload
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
