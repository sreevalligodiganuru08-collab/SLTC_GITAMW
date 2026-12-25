import base64
from io import BytesIO
from datetime import timedelta
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
import pymupdf
from PIL import Image, ImageDraw
from reportlab.pdfgen import canvas

from .models import Certificate, Course, Enrollment, Hackathon, HackathonRegistration, HackathonSubmission, User


class PortalAuthTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        csrf_headers(self.client)

    def register_student(self, client=None, username="member", email="member@example.com"):
        client = client or self.client
        return client.post(
            "/api/auth/register/",
            {
                "full_name": "SLTC Member",
                "username": username,
                "email": email,
                "password": "SafePass!2026",
                "password_confirm": "SafePass!2026",
                "role": "student",
            },
            format="json",
            **csrf_headers(client),
        )

    def sign_in(self, client, username, email, password="SafePass!2026", role="student"):
        return client.post(
            "/api/auth/login/",
            {
                "username": username,
                "email": email,
                "password": password,
                "role": role,
            },
            format="json",
            **csrf_headers(client),
        )

    def portal_user(self, username, role):
        user = User.objects.create_user(
            username=username, email="{}@example.com".format(username),
            password="SafePass!2026", full_name=username.title(), role=role,
        )
        client = APIClient()
        client.force_authenticate(user=user)
        return user, client

    def create_hackathon(self, lead_client, results_published=False):
        now = timezone.now()
        response = lead_client.post(
            "/api/hackathons/",
            {
                "title": "Verified build challenge",
                "description": "A test-only event.",
                "short_description": "A short student-facing summary.",
                "participant_requirements": "Bring a laptop.",
                "theme": "Accessible technology",
                "domains": ["Artificial Intelligence"],
                "domain_selection_mode": "single",
                "starts_at": (now - timedelta(minutes=5)).isoformat(),
                "ends_at": (now + timedelta(days=2)).isoformat(),
                "problem_statement_reveal_at": (now - timedelta(minutes=5)).isoformat(),
                "min_team_size": 1,
                "max_team_size": 3,
                "allow_solo": True,
                "is_published": True,
                "results_published": results_published,
                "rounds": [{
                    "name": "Round 1",
                    "starts_at": (now - timedelta(minutes=5)).isoformat(),
                    "ends_at": (now + timedelta(days=1)).isoformat(),
                    "submission_deadline": (now + timedelta(hours=1)).isoformat(),
                    "allowed_file_types": [".pdf"],
                    "max_upload_mb": 2,
                    "evaluation_criteria": [
                        {"name": "Innovation", "max_score": 60},
                        {"name": "Impact", "max_score": 40},
                    ],
                }],
            }, format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_registration_hashes_password_and_rejects_duplicate_identity(self):
        response = self.register_student()
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(username="member")
        self.assertNotEqual(user.password, "SafePass!2026")
        self.assertTrue(user.check_password("SafePass!2026"))
        self.assertEqual(self.register_student().status_code, 400)
        self.assertEqual(
            self.register_student(username="unused", email="MEMBER@example.com").status_code, 400
        )

    def test_lead_can_update_profile_email_and_position_without_changing_access_role(self):
        lead, client = self.portal_user("profilelead", User.Role.LEAD)

        response = client.patch(
            "/api/profile/",
            {
                "email": "updated-lead@example.com",
                "position": "Technical Lead",
                "role": User.Role.STUDENT,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        lead.refresh_from_db()
        self.assertEqual(lead.email, "updated-lead@example.com")
        self.assertEqual(lead.position, "Technical Lead")
        self.assertEqual(lead.role, User.Role.LEAD)
        current_user = client.get("/api/auth/me/")
        self.assertEqual(current_user.status_code, 200, current_user.data)
        self.assertEqual(current_user.data["email"], "updated-lead@example.com")
        self.assertEqual(current_user.data["position"], "Technical Lead")

    def test_student_cannot_update_lead_position(self):
        student, client = self.portal_user("profilestudent", User.Role.STUDENT)

        response = client.patch(
            "/api/profile/",
            {"position": "Community Lead"},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        student.refresh_from_db()
        self.assertEqual(student.position, "")

    def test_login_requires_matching_role_password_and_csrf(self):
        self.register_student()
        no_csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_blocked = no_csrf_client.post(
            "/api/auth/login/",
            {
                "username": "member",
                "email": "member@example.com",
                "password": "SafePass!2026",
                "role": "student",
            },
            format="json",
        )
        self.assertEqual(csrf_blocked.status_code, 403)
        response = self.sign_in(self.client, "member", "member@example.com", role="lead")
        self.assertEqual(response.status_code, 400)
        response = self.sign_in(
            self.client, "member", "member@example.com", password="incorrect"
        )
        self.assertEqual(response.status_code, 400)
        response = self.sign_in(self.client, "member", "member@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)
        logout = self.client.post(
            "/api/auth/logout/",
            {},
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 403)

    def test_student_cannot_manage_content_or_view_lead_analytics(self):
        self.register_student()
        self.sign_in(self.client, "member", "member@example.com")
        create = self.client.post(
            "/api/courses/",
            {"title": "Restricted", "description": "Not allowed"},
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(create.status_code, 403)
        self.assertEqual(self.client.get("/api/analytics/").status_code, 403)
        self.assertEqual(Course.objects.count(), 0)

    def test_lead_registration_requires_server_side_invitation(self):
        response = self.client.post(
            "/api/auth/register/",
            {
                "full_name": "New Lead",
                "username": "lead",
                "email": "lead@example.com",
                "password": "SafePass!2026",
                "password_confirm": "SafePass!2026",
                "role": "lead",
                "lead_invite_code": "guess",
            },
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(username="lead").exists())

    @override_settings(SLTC_LEAD_INVITE_CODE="test-invitation")
    def test_lead_can_publish_course_and_student_can_track_completion(self):
        registration = self.client.post(
            "/api/auth/register/",
            {
                "full_name": "Authorized Lead",
                "username": "leadmember",
                "email": "lead@example.com",
                "password": "SafePass!2026",
                "password_confirm": "SafePass!2026",
                "role": "lead",
                "lead_invite_code": "test-invitation",
            },
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(registration.status_code, 201)
        self.sign_in(self.client, "leadmember", "lead@example.com", role="lead")
        created = self.client.post(
            "/api/courses/",
            {
                "title": "Published course",
                "description": "Learning material",
                "resources": ["https://example.com/guide"],
                "is_published": True,
            },
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(created.status_code, 201, created.data)

        student = APIClient(enforce_csrf_checks=True)
        csrf_headers(student)
        self.register_student(student, "learner", "learner@example.com")
        self.sign_in(student, "learner", "learner@example.com")
        # Course access control: students confirm their branch and year before seeing courses.
        self.assertEqual(student.get("/api/courses/").data, [])
        confirmed = student.post(
            "/api/courses/access/",
            {"branch": "CSE (AI&ML)", "year_of_study": 3},
            format="json",
            **csrf_headers(student),
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        listing = student.get("/api/courses/")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data[0]["resources"], ["https://example.com/guide"])

        enrolled = student.post(
            "/api/courses/{}/enroll/".format(created.data["id"]),
            {},
            format="json",
            **csrf_headers(student),
        )
        self.assertEqual(enrolled.status_code, 201)
        # Completion is recorded by the course Lead, not self-reported by the student.
        self_marked = student.patch(
            "/api/enrollments/{}/".format(enrolled.data["id"]),
            {"status": "completed"},
            format="json",
            **csrf_headers(student),
        )
        self.assertEqual(self_marked.status_code, 403)
        completed = self.client.patch(
            "/api/enrollments/{}/".format(enrolled.data["id"]),
            {"status": "completed"},
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(completed.status_code, 200)
        self.assertEqual(completed.data["status"], "completed")
        self.assertEqual(Enrollment.objects.count(), 1)

        now = timezone.now()
        hackathon = self.client.post(
            "/api/hackathons/",
            {
                "title": "Community build",
                "description": "A verified test challenge",
                "starts_at": (now - timedelta(minutes=5)).isoformat(),
                "ends_at": (now + timedelta(hours=2)).isoformat(),
                "problem_statement_reveal_at": (now - timedelta(minutes=5)).isoformat(),
                "is_published": True,
                "domains": ["Open Innovation"],
                "problem_statements": ["Build a helpful tool"],
                "rounds": [{
                    "name": "Round 1",
                    "starts_at": (now - timedelta(minutes=2)).isoformat(),
                    "ends_at": (now + timedelta(hours=1)).isoformat(),
                    "submission_deadline": (now + timedelta(minutes=45)).isoformat(),
                }],
            },
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(hackathon.status_code, 201, hackathon.data)
        registration = student.post(
            "/api/hackathons/{}/register/".format(hackathon.data["id"]),
            {"team_name": "Verification Team", "selected_domain_ids": [hackathon.data["domains"][0]["id"]]},
            format="json",
            **csrf_headers(student),
        )
        self.assertEqual(registration.status_code, 201)
        submission = student.post(
            "/api/hackathons/{}/submissions/".format(hackathon.data["id"]),
            {
                "round_name": "Round 1",
                "submission_url": "https://example.com/project",
                "submission_notes": "Test submission",
            },
            format="json",
            **csrf_headers(student),
        )
        self.assertEqual(submission.status_code, 201, submission.data)
        self.assertEqual(HackathonSubmission.objects.count(), 1)
        reviewed = self.client.patch(
            "/api/hackathon-submissions/{}/review/".format(submission.data["id"]),
            {"evaluation_status": "accepted", "evaluation_notes": "Ready"},
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(reviewed.status_code, 200)
        student_activity = student.get("/api/activity/")
        student_submission = student_activity.data["hackathons"][0]["submissions"][0]
        self.assertNotIn("evaluation_status", student_submission)

        # Results cannot be published until every submission has a score.
        unscored_publish = self.client.patch(
            "/api/hackathons/{}/".format(hackathon.data["id"]),
            {"results_published": True},
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(unscored_publish.status_code, 400)
        self.assertIn("results_published", unscored_publish.data)
        scored = self.client.patch(
            "/api/hackathon-submissions/{}/review/".format(submission.data["id"]),
            {"evaluation_score": 85},
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(scored.status_code, 200, scored.data)

        published = self.client.patch(
            "/api/hackathons/{}/".format(hackathon.data["id"]),
            {"results_published": True},
            format="json",
            **csrf_headers(self.client),
        )
        self.assertEqual(published.status_code, 200, published.data)
        student_activity = student.get("/api/activity/")
        student_submission = student_activity.data["hackathons"][0]["submissions"][0]
        self.assertEqual(student_submission["evaluation_status"], "accepted")
        self.assertEqual(student_submission["evaluation_notes"], "Ready")
        self.assertEqual(student_submission["evaluation_score"], 85)

    def test_team_invite_is_one_time_and_membership_is_hackathon_scoped(self):
        lead, lead_client = self.portal_user("teamlead", User.Role.LEAD)
        student, student_client = self.portal_user("teamstudent", User.Role.STUDENT)
        teammate, teammate_client = self.portal_user("teammate", User.Role.STUDENT)
        hackathon = self.create_hackathon(lead_client)

        created = student_client.post(
            "/api/hackathons/{}/teams/".format(hackathon["id"]),
            {"name": "Accessible Builders", "selected_domain_ids": [hackathon["domains"][0]["id"]]}, format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["member_count"], 1)
        self.assertTrue(created.data["invite_code"])

        joined = teammate_client.post(
            "/api/hackathons/teams/join/",
            {"invite_code": created.data["invite_code"]}, format="json",
        )
        self.assertEqual(joined.status_code, 201, joined.data)
        self.assertEqual(joined.data["selected_domains"], [{"id": hackathon["domains"][0]["id"], "name": "Artificial Intelligence"}])
        duplicate = teammate_client.post(
            "/api/hackathons/teams/join/",
            {"invite_code": created.data["invite_code"]}, format="json",
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(student_client.get("/api/hackathons/{}/teams/".format(hackathon["id"])).data[0]["member_count"], 2)
        self.assertEqual(lead_client.get("/api/hackathons/{}/teams/".format(hackathon["id"])).status_code, 200)

    def test_certificate_signature_upload_and_pdf_placement(self):
        lead, lead_client = self.portal_user("signaturelead", User.Role.LEAD)
        student, student_client = self.portal_user("signaturestudent", User.Role.STUDENT)
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            png_buffer = BytesIO()
            image = Image.new("RGBA", (500, 180), (255, 255, 255, 0))
            ImageDraw.Draw(image).line((30, 120, 440, 40), fill=(16, 42, 82, 255), width=7)
            image.save(png_buffer, format="PNG")
            png = png_buffer.getvalue()

            preview = lead_client.post(
                "/api/certificate-signature-preview/",
                {"signature_file": SimpleUploadedFile("lead-signature.png", png, content_type="image/png")},
                format="multipart",
            )
            self.assertEqual(preview.status_code, 200, preview.data)
            self.assertTrue(preview.data["data"].startswith("data:image/png;base64,"))
            self.assertEqual(
                student_client.post(
                    "/api/certificate-signature-preview/",
                    {"signature_file": SimpleUploadedFile("lead-signature.png", png, content_type="image/png")},
                    format="multipart",
                ).status_code,
                400,
            )

            pdf_buffer = BytesIO()
            pdf_canvas = canvas.Canvas(pdf_buffer)
            pdf_canvas.line(40, 40, 280, 120)
            pdf_canvas.save()
            pdf_preview = lead_client.post(
                "/api/certificate-signature-preview/",
                {"signature_file": SimpleUploadedFile("member-signature.pdf", pdf_buffer.getvalue(), content_type="application/pdf")},
                format="multipart",
            )
            self.assertEqual(pdf_preview.status_code, 200, pdf_preview.data)
            self.assertTrue(base64.b64decode(pdf_preview.data["data"].split(",", 1)[1]).startswith(b"\x89PNG"))

            created = lead_client.post("/api/certificates/", {
                "certificate_type": "Participation Certificate",
                "event_name": "Signature test event",
                "title": "Participation Certificate",
                "description": "Recognized for successfully completing a carefully prepared certificate rendering exercise",
                "event_date": timezone.localdate().isoformat(),
                "completion_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
                "issue_date": timezone.localdate().isoformat(),
                "recipients": [{"name": student.full_name, "user_id": student.id}],
                "community_lead_signature_data": preview.data["data"],
                "community_member_signature_data": pdf_preview.data["data"],
            }, format="json")
            self.assertEqual(created.status_code, 201, created.data)
            certificate = Certificate.objects.get(pk=created.data[0]["id"])
            self.assertTrue(certificate.community_lead_signature)
            self.assertTrue(certificate.community_member_signature)
            self.assertEqual(student_client.get(
                "/api/general-certificates/{}/download/".format(certificate.pk)
            ).status_code, 404)
            download = lead_client.get("/api/general-certificates/{}/download/".format(certificate.pk))
            self.assertEqual(download.status_code, 200)
            self.assertTrue(download.content.startswith(b"%PDF-"))
            pdf_document = pymupdf.open(stream=download.content, filetype="pdf")
            pdf_page = pdf_document[0]
            text_blocks = pdf_page.get_text("blocks")
            name_block = next(block for block in text_blocks if student.full_name in block[4])
            description_block = next(block for block in text_blocks if "Recognized for successfully" in block[4])
            date_block = next(block for block in text_blocks if "Event dates:" in block[4])
            self.assertLess(name_block[3], description_block[1])
            self.assertLess(description_block[3], date_block[1])

    def test_hackathon_certificate_keeps_a_long_venue_or_mode(self):
        # Hackathon certificates copy venue_or_mode into event_mode, so the column must be as wide.
        self.assertGreaterEqual(
            Certificate._meta.get_field("event_mode").max_length,
            Hackathon._meta.get_field("venue_or_mode").max_length,
        )
        lead, lead_client = self.portal_user("venuelead", User.Role.LEAD)
        student, student_client = self.portal_user("venuestudent", User.Role.STUDENT)
        hackathon = self.create_hackathon(lead_client)
        registered = student_client.post(
            "/api/hackathons/{}/register/".format(hackathon["id"]),
            {"team_name": "Venue Team", "selected_domain_ids": [hackathon["domains"][0]["id"]]},
            format="json",
        )
        self.assertEqual(registered.status_code, 201, registered.data)
        # The longest venue a hackathon can hold; the 10 real certificates store 71 characters.
        venue_limit = Hackathon._meta.get_field("venue_or_mode").max_length
        prefix = "Mode: Offline,  Venue: GITAMW Engineering College Autonomous, Proddatur"
        long_venue = (prefix + " - Main Auditorium" * 12)[:venue_limit]
        Hackathon.objects.filter(pk=hackathon["id"]).update(venue_or_mode=long_venue)

        created = lead_client.post("/api/certificates/", {
            "certificate_type": "Participation Certificate",
            "event_name": "Ignored for hackathon certificates",
            "title": "Participation Certificate",
            "hackathon_id": hackathon["id"],
            "recipients": [{"name": student.full_name, "user_id": student.id}],
        }, format="json")

        self.assertEqual(created.status_code, 201, created.data)
        certificate = Certificate.objects.get(pk=created.data[0]["id"])
        self.assertEqual(len(long_venue), venue_limit)
        self.assertEqual(certificate.event_mode, long_venue)

    def test_problem_statements_are_lead_managed_and_student_filtered(self):
        lead, lead_client = self.portal_user("problemlead", User.Role.LEAD)
        student, student_client = self.portal_user("problemstudent", User.Role.STUDENT)
        hackathon = self.create_hackathon(lead_client)
        draft = lead_client.post(
            "/api/hackathons/{}/problems/".format(hackathon["id"]),
            {"title": "Draft brief", "description": "Not ready", "is_published": False},
            format="json",
        )
        self.assertEqual(draft.status_code, 201, draft.data)
        published = lead_client.post(
            "/api/hackathons/{}/problems/".format(hackathon["id"]),
            {"title": "Published brief", "description": "Build a useful tool", "is_published": True},
            format="json",
        )
        self.assertEqual(published.status_code, 201, published.data)
        listing = student_client.get("/api/hackathons/{}/problems/".format(hackathon["id"]))
        self.assertEqual([row["title"] for row in listing.data], ["Published brief"])
        self.assertEqual(student_client.patch(
            "/api/problem-statements/{}/".format(published.data["id"]),
            {"is_published": False}, format="json",
        ).status_code, 403)

    def test_problem_statements_remain_locked_until_reveal_and_are_domain_scoped(self):
        lead, lead_client = self.portal_user("reveallead", User.Role.LEAD)
        student, student_client = self.portal_user("revealstudent", User.Role.STUDENT)
        hackathon = self.create_hackathon(lead_client)
        now = timezone.now()
        reveal_at = now + timedelta(minutes=30)
        scheduled = lead_client.patch(
            "/api/hackathons/{}/".format(hackathon["id"]),
            {"problem_statement_reveal_at": reveal_at.isoformat()}, format="json",
        )
        self.assertEqual(scheduled.status_code, 200, scheduled.data)
        domain_id = hackathon["domains"][0]["id"]
        published = lead_client.post(
            "/api/hackathons/{}/problems/".format(hackathon["id"]),
            {"title": "Locked challenge", "description": "Hidden until reveal.",
             "domain_id": domain_id, "is_published": True}, format="json",
        )
        self.assertEqual(published.status_code, 201, published.data)
        self.assertEqual(published.data["domain"]["id"], domain_id)
        locked_list = student_client.get("/api/hackathons/{}/problems/".format(hackathon["id"]))
        self.assertEqual(locked_list.status_code, 423)
        locked_detail = student_client.get("/api/problem-statements/{}/".format(published.data["id"]))
        self.assertEqual(locked_detail.status_code, 404)

        team = student_client.post(
            "/api/hackathons/{}/teams/".format(hackathon["id"]),
            {"name": "Reveal team"}, format="json",
        )
        self.assertEqual(team.status_code, 201, team.data)
        self.assertEqual(team.data["selected_domain"]["id"], domain_id)
        locked_selection = student_client.post(
            "/api/teams/{}/problem-statement/".format(team.data["id"]),
            {"problem_statement_id": published.data["id"]}, format="json",
        )
        self.assertEqual(locked_selection.status_code, 400)

        opened = lead_client.patch(
            "/api/hackathons/{}/".format(hackathon["id"]),
            {"problem_statement_reveal_at": (now - timedelta(seconds=1)).isoformat()}, format="json",
        )
        self.assertEqual(opened.status_code, 200, opened.data)
        unlocked = student_client.get("/api/hackathons/{}/problems/".format(hackathon["id"]))
        self.assertEqual([row["id"] for row in unlocked.data], [published.data["id"]])
        selection = student_client.post(
            "/api/teams/{}/problem-statement/".format(team.data["id"]),
            {"problem_statement_id": published.data["id"]}, format="json",
        )
        self.assertEqual(selection.status_code, 200, selection.data)
        self.assertEqual(selection.data["selected_problem_statement"]["id"], published.data["id"])

    def test_reveal_schedule_changes_notify_registered_students_once(self):
        lead, lead_client = self.portal_user("scheduleleadnotify", User.Role.LEAD)
        student, student_client = self.portal_user("schedulestudentnotify", User.Role.STUDENT)
        hackathon = self.create_hackathon(lead_client)
        registration = student_client.post(
            "/api/hackathons/{}/teams/".format(hackathon["id"]),
            {"name": "Schedule notification team"}, format="json",
        )
        self.assertEqual(registration.status_code, 201, registration.data)
        changed_time = timezone.now() + timedelta(hours=1)
        changed_rounds = list(hackathon["rounds"])
        changed_rounds[0] = {**changed_rounds[0], "submission_deadline": (timezone.now() + timedelta(hours=12)).isoformat()}
        response = lead_client.patch(
            "/api/hackathons/{}/".format(hackathon["id"]),
            {"problem_statement_reveal_at": changed_time.isoformat(), "rounds": changed_rounds}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        notices = student_client.get("/api/hackathon-notifications/")
        reveal_notices = [notice for notice in notices.data if notice["title"] == "Problem statement reveal time changed"]
        self.assertEqual(len(reveal_notices), 1)
        self.assertIn(hackathon["title"], reveal_notices[0]["message"])
        self.assertIn("problem statements", reveal_notices[0]["message"])
        self.assertTrue(any(notice["title"] == "Round 1 Submission Deadline updated" for notice in notices.data))

        repeated = lead_client.patch(
            "/api/hackathons/{}/".format(hackathon["id"]),
            {"problem_statement_reveal_at": changed_time.isoformat(), "rounds": changed_rounds}, format="json",
        )
        self.assertEqual(repeated.status_code, 200, repeated.data)
        notices = student_client.get("/api/hackathon-notifications/")
        self.assertEqual(
            len([notice for notice in notices.data if notice["title"] == "Problem statement reveal time changed"]),
            1,
        )
        self.assertEqual(
            len([notice for notice in notices.data if notice["title"] == "Round 1 Submission Deadline updated"]),
            1,
        )

    def test_team_problem_statement_selection_rejects_a_different_domain(self):
        lead, lead_client = self.portal_user("problemchoicelead", User.Role.LEAD)
        student, student_client = self.portal_user("problemchoicestudent", User.Role.STUDENT)
        now = timezone.now()
        event = lead_client.post("/api/hackathons/", {
            "title": "Domain scoped challenges", "description": "Choose one domain.",
            "starts_at": (now - timedelta(minutes=5)).isoformat(),
            "ends_at": (now + timedelta(days=2)).isoformat(),
            "problem_statement_reveal_at": (now - timedelta(minutes=5)).isoformat(),
            "is_published": True, "domain_selection_mode": "multiple",
            "domains": ["Artificial Intelligence", "Web Development"],
        }, format="json")
        self.assertEqual(event.status_code, 201, event.data)
        first_domain, second_domain = [domain["id"] for domain in event.data["domains"]]
        ai = lead_client.post("/api/hackathons/{}/problems/".format(event.data["id"]), {
            "title": "AI challenge", "description": "Build an AI tool.",
            "domain_id": first_domain, "is_published": True,
        }, format="json")
        web = lead_client.post("/api/hackathons/{}/problems/".format(event.data["id"]), {
            "title": "Web challenge", "description": "Build a web tool.",
            "domain_id": second_domain, "is_published": True,
        }, format="json")
        self.assertEqual(ai.status_code, 201, ai.data)
        self.assertEqual(web.status_code, 201, web.data)
        team = student_client.post("/api/hackathons/{}/teams/".format(event.data["id"]), {
            "name": "Web domain team", "selected_domain_ids": [second_domain],
        }, format="json")
        self.assertEqual(team.status_code, 201, team.data)
        self.assertEqual(team.data["selected_domain"]["id"], second_domain)
        wrong_domain = student_client.post("/api/teams/{}/problem-statement/".format(team.data["id"]), {
            "problem_statement_id": ai.data["id"],
        }, format="json")
        self.assertEqual(wrong_domain.status_code, 400)
        selected = student_client.post("/api/teams/{}/problem-statement/".format(team.data["id"]), {
            "problem_statement_id": web.data["id"],
        }, format="json")
        self.assertEqual(selected.status_code, 200, selected.data)
        self.assertEqual(selected.data["selected_problem_statement"]["domain"]["id"], second_domain)

    def test_scoring_publication_leaderboard_and_certificates(self):
        lead, lead_client = self.portal_user("scorelead", User.Role.LEAD)
        student, student_client = self.portal_user("scorestudent", User.Role.STUDENT)
        other, other_client = self.portal_user("otherstudent", User.Role.STUDENT)
        hackathon = self.create_hackathon(lead_client)
        team = student_client.post(
            "/api/hackathons/{}/teams/".format(hackathon["id"]),
            {"name": "Score team", "selected_domain_ids": [hackathon["domains"][0]["id"]]}, format="json",
        )
        submitted = student_client.post(
            "/api/hackathons/{}/submissions/".format(hackathon["id"]),
            {"round_name": "Round 1", "project_description": "Working prototype"}, format="json",
        )
        self.assertEqual(submitted.status_code, 201, submitted.data)
        rejected_score = lead_client.patch(
            "/api/hackathon-submissions/{}/review/".format(submitted.data["id"]),
            {"evaluation_status": "accepted", "evaluation_score": 101}, format="json",
        )
        self.assertEqual(rejected_score.status_code, 400)
        reviewed = lead_client.patch(
            "/api/hackathon-submissions/{}/review/".format(submitted.data["id"]),
            {"evaluation_status": "accepted", "evaluation_score": 92, "evaluation_notes": "Strong work."},
            format="json",
        )
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        reopened = lead_client.patch(
            "/api/hackathon-submissions/{}/review/".format(submitted.data["id"]),
            {"evaluation_status": "accepted", "evaluation_score": 92,
             "evaluation_notes": "Strong work.", "is_resubmission_enabled": True}, format="json",
        )
        self.assertEqual(reopened.status_code, 200, reopened.data)
        reopen_notices = student_client.get("/api/hackathon-notifications/")
        self.assertEqual(
            len([notice for notice in reopen_notices.data if notice["title"] == "Round 1 reopened for resubmission"]),
            1,
        )
        hidden = student_client.get("/api/activity/").data["hackathons"][0]["submissions"][0]
        self.assertNotIn("evaluation_score", hidden)
        self.assertFalse(student_client.get("/api/hackathons/{}/leaderboard/".format(hackathon["id"])).data["published"])

        published = lead_client.patch(
            "/api/hackathons/{}/".format(hackathon["id"]), {"results_published": True}, format="json",
        )
        self.assertEqual(published.status_code, 200, published.data)
        board = student_client.get("/api/hackathons/{}/leaderboard/".format(hackathon["id"]))
        self.assertEqual(board.status_code, 200)
        self.assertEqual(board.data["results"][0]["total_score"], 92)

        issued = lead_client.post(
            "/api/hackathons/{}/certificates/".format(hackathon["id"]),
            {"registration_id": HackathonRegistration.objects.get(
                hackathon_id=hackathon["id"], user=student
            ).id, "category": "Finalist"}, format="json",
        )
        self.assertEqual(issued.status_code, 201, issued.data)
        pdf = student_client.get("/api/certificates/{}/download/".format(issued.data["id"]))
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF-1.4"))
        self.assertGreater(len(pdf.content), 5000)
        self.assertEqual(other_client.get("/api/certificates/{}/download/".format(issued.data["id"])).status_code, 404)

        unified = lead_client.post(
            "/api/certificates/",
            {
                "hackathon_id": hackathon["id"],
                "certificate_type": "Participation Certificate",
                "event_name": "Ignored in favor of event record",
                "title": "Participation Certificate",
                "description": "Recognized for participating",
                "issue_date": timezone.localdate().isoformat(),
                "template": "classic-gold",
                "recipients": [{
                    "user_id": student.id,
                    "name": student.full_name,
                    "recipient_id": student.username,
                    "team_name": "Score team",
                }],
            },
            format="json",
        )
        self.assertEqual(unified.status_code, 201, unified.data)
        self.assertEqual(unified.data[0]["college"], "Gounthami Institute of Technology and Management for Women ( Autonomous )")
        self.assertEqual(unified.data[0]["team_id"], team.data["id"])
        self.assertEqual(unified.data[0]["second_signatory_name"], "Community Member")
        self.assertEqual(unified.data[0]["event_start_date"], hackathon["starts_at"][:10])
        self.assertEqual(unified.data[0]["event_end_date"], hackathon["ends_at"][:10])
        published_certificates = lead_client.post(
            "/api/hackathons/{}/certificates/publish/".format(hackathon["id"]),
            {"ids": [unified.data[0]["id"]]},
            format="json",
        )
        self.assertEqual(published_certificates.data["published"], 1)

        event_certificates = student_client.get(
            "/api/hackathons/{}/certificates/".format(hackathon["id"])
        )
        self.assertEqual(event_certificates.status_code, 200)
        event_certificate = next(
            item for item in event_certificates.data
            if item["certificate_id"] == unified.data[0]["certificate_id"]
        )
        self.assertEqual(event_certificate["download_url"], "/api/general-certificates/{}/download/".format(unified.data[0]["id"]))
        self.assertEqual(student_client.get(event_certificate["download_url"]).status_code, 200)
        self.assertEqual(other_client.get(event_certificate["download_url"]).status_code, 404)
        self.assertIn(
            unified.data[0]["certificate_id"],
            [item["certificate_id"] for item in student_client.get("/api/certificates/").data],
        )

    def test_round_submission_fields_are_configured_and_validated_per_round(self):
        lead, lead_client = self.portal_user("dynamicfieldslead", User.Role.LEAD)
        student, student_client = self.portal_user("dynamicfieldstudent", User.Role.STUDENT)
        hackathon = self.create_hackathon(lead_client)
        rounds = list(hackathon["rounds"])
        rounds[0] = {
            **rounds[0],
            "submission_fields": [
                {"key": "proposal", "label": "Proposal", "type": "text", "required": True, "max_length": 500},
                {"key": "repository", "label": "GitHub repository", "type": "url", "required": True},
                {"key": "deck", "label": "Project deck", "type": "file", "required": True,
                 "allowed_file_types": [".pdf"], "max_upload_mb": 1, "max_files": 1},
            ],
        }
        round_three_start = timezone.now() + timedelta(days=1, minutes=5)
        rounds.append({
            **rounds[0],
            "name": "Round 3",
            "starts_at": round_three_start.isoformat(),
            "ends_at": (round_three_start + timedelta(hours=2)).isoformat(),
            "submission_deadline": (round_three_start + timedelta(hours=1)).isoformat(),
            "submission_fields": [
                {"key": "slides", "label": "Presentation", "type": "file", "required": True,
                 "allowed_file_types": [".pptx"], "max_upload_mb": 5, "max_files": 1},
                {"key": "demo", "label": "Demo URL", "type": "url", "required": True},
            ],
        })
        updated = lead_client.patch(
            "/api/hackathons/{}/".format(hackathon["id"]), {"rounds": rounds}, format="json",
        )
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual(updated.data["rounds"][0]["submission_fields"], rounds[0]["submission_fields"])
        self.assertEqual(updated.data["rounds"][1]["submission_fields"], rounds[1]["submission_fields"])
        student_client.post(
            "/api/hackathons/{}/teams/".format(hackathon["id"]),
            {"name": "Dynamic team", "selected_domain_ids": [hackathon["domains"][0]["id"]]}, format="json",
        )
        missing = student_client.post(
            "/api/hackathons/{}/submissions/".format(hackathon["id"]),
            {"round_name": "Round 1", "submission_data": {"proposal": "A good proposal"}}, format="json",
        )
        self.assertEqual(missing.status_code, 400)
        with TemporaryDirectory() as media_dir:
            with override_settings(MEDIA_ROOT=media_dir):
                accepted = student_client.post(
                    "/api/hackathons/{}/submissions/".format(hackathon["id"]),
                    {"round_name": "Round 1", "submission_data": '{"proposal":"A good proposal","repository":"https://github.com/example/project"}',
                     "file:deck": SimpleUploadedFile("deck.pdf", b"pdf test content", content_type="application/pdf")},
                    format="multipart",
                )
        self.assertEqual(accepted.status_code, 201, accepted.data)
        self.assertEqual(accepted.data["submission_data"]["repository"], "https://github.com/example/project")
        self.assertEqual(accepted.data["files"][0]["field_key"], "deck")

    def test_submission_upload_is_private_and_file_size_and_type_checked(self):
        lead, lead_client = self.portal_user("filelead", User.Role.LEAD)
        student, student_client = self.portal_user("filestudent", User.Role.STUDENT)
        other, other_client = self.portal_user("fileother", User.Role.STUDENT)
        hackathon = self.create_hackathon(lead_client)
        student_client.post(
            "/api/hackathons/{}/teams/".format(hackathon["id"]),
            {"name": "File team", "selected_domain_ids": [hackathon["domains"][0]["id"]]}, format="json",
        )
        submitted = student_client.post(
            "/api/hackathons/{}/submissions/".format(hackathon["id"]),
            {"round_name": "Round 1", "project_description": "Prototype"}, format="json",
        )
        with TemporaryDirectory() as media_dir:
            with override_settings(MEDIA_ROOT=media_dir):
                upload = student_client.post(
                    "/api/hackathon-submissions/{}/files/".format(submitted.data["id"]),
                    {"file": SimpleUploadedFile("prototype.pdf", b"verified test PDF", content_type="application/pdf")},
                    format="multipart",
                )
                self.assertEqual(upload.status_code, 201, upload.data)
                download = student_client.get(upload.data["download_url"])
                self.assertEqual(download.status_code, 200)
                download.close()
                self.assertEqual(other_client.get(upload.data["download_url"]).status_code, 404)
                rejected = student_client.post(
                    "/api/hackathon-submissions/{}/files/".format(submitted.data["id"]),
                    {"file": SimpleUploadedFile("payload.exe", b"no", content_type="application/octet-stream")},
                    format="multipart",
                )
                self.assertEqual(rejected.status_code, 400)

    def test_hackathon_schedule_settings_and_solo_only_registration(self):
        lead, lead_client = self.portal_user("builderlead", User.Role.LEAD)
        student, student_client = self.portal_user("soloentry", User.Role.STUDENT)
        hackathon = self.create_hackathon(lead_client)
        update = lead_client.patch(
            "/api/hackathons/{}/".format(hackathon["id"]),
            {"venue_or_mode": "Online", "allow_teams": False, "allow_solo": True,
             "short_description": "Short summary", "participant_requirements": "Laptop required"},
            format="json",
        )
        self.assertEqual(update.status_code, 200, update.data)
        self.assertEqual(update.data["venue_or_mode"], "Online")
        self.assertEqual(update.data["short_description"], "Short summary")
        self.assertEqual(update.data["participant_requirements"], "Laptop required")
        self.assertFalse(update.data["allow_teams"])
        created = student_client.post(
            "/api/hackathons/{}/teams/".format(hackathon["id"]),
            {"name": "Solo participant (solo)", "selected_domain_ids": [hackathon["domains"][0]["id"]]}, format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        self.assertNotIn("invite_code", created.data)
        invite = student_client.post(
            "/api/teams/{}/invite/".format(created.data["id"]), {}, format="json",
        )
        self.assertEqual(invite.status_code, 400)

    def test_hackathon_domain_selection_modes_are_saved_and_enforced(self):
        lead, lead_client = self.portal_user("domainlead", User.Role.LEAD)
        one, one_client = self.portal_user("domainone", User.Role.STUDENT)
        multi, multi_client = self.portal_user("domainmulti", User.Role.STUDENT)
        single_event = self.create_hackathon(lead_client)
        single_domain = single_event["domains"][0]
        listing = one_client.get("/api/hackathons/")
        self.assertEqual(listing.data[0]["domain_selection_mode"], "single")
        self.assertEqual([domain["name"] for domain in listing.data[0]["domains"]], ["Artificial Intelligence"])
        registered = one_client.post("/api/hackathons/{}/teams/".format(single_event["id"]),
                                      {"name": "Fixed domain"}, format="json")
        self.assertEqual(registered.status_code, 201, registered.data)
        saved = one_client.get("/api/activity/").data["hackathons"][0]
        self.assertEqual([(domain["id"], domain["name"]) for domain in saved["selected_domains"]],
                         [(single_domain["id"], single_domain["name"])])
        invalid_fixed, invalid_fixed_client = self.portal_user("domainfixedinvalid", User.Role.STUDENT)
        wrong_fixed = invalid_fixed_client.post("/api/hackathons/{}/teams/".format(single_event["id"]),
                                                {"name": "Wrong fixed domain", "selected_domain_ids": [999999]}, format="json")
        self.assertEqual(wrong_fixed.status_code, 400)

        now = timezone.now()
        invalid, invalid_client = self.portal_user("domaininvalid", User.Role.STUDENT)
        multi_created = lead_client.post("/api/hackathons/", {
            "title": "Multiple domain event", "description": "Choose relevant areas.",
            "starts_at": (now - timedelta(minutes=1)).isoformat(),
            "ends_at": (now + timedelta(days=2)).isoformat(), "is_published": True,
            "problem_statement_reveal_at": (now - timedelta(minutes=1)).isoformat(),
            "domain_selection_mode": "multiple", "domains": ["AI", "Web", "IoT", "Cloud", "Open Innovation"],
        }, format="json")
        self.assertEqual(multi_created.status_code, 201, multi_created.data)
        selected_ids = [domain["id"] for domain in multi_created.data["domains"]]
        missing = invalid_client.post("/api/hackathons/{}/teams/".format(multi_created.data["id"]),
                                      {"name": "Missing domain"}, format="json")
        self.assertEqual(missing.status_code, 400)
        too_many = invalid_client.post("/api/hackathons/{}/teams/".format(multi_created.data["id"]),
                                       {"name": "Too many domains", "selected_domain_ids": selected_ids[:2]}, format="json")
        self.assertEqual(too_many.status_code, 400)
        outsider = invalid_client.post("/api/hackathons/{}/teams/".format(multi_created.data["id"]),
                                       {"name": "Outside domain", "selected_domain_ids": [999999]}, format="json")
        self.assertEqual(outsider.status_code, 400)
        selected_id = selected_ids[1]
        created_team = multi_client.post("/api/hackathons/{}/teams/".format(multi_created.data["id"]),
                                         {"name": "Several domains", "selected_domain_ids": [selected_id]}, format="json")
        self.assertEqual(created_team.status_code, 201, created_team.data)
        self.assertEqual(created_team.data["selected_domains"][0]["id"], selected_id)
        saved_multi = multi_client.get("/api/activity/").data["hackathons"][0]
        self.assertEqual(saved_multi["selected_domains"][0]["id"], selected_id)
        peer, peer_client = self.portal_user("domainpeer", User.Role.STUDENT)
        mismatched_join = peer_client.post("/api/hackathons/teams/join/",
                                           {"invite_code": created_team.data["invite_code"],
                                            "selected_domain_ids": [selected_ids[0]]}, format="json")
        self.assertEqual(mismatched_join.status_code, 400)
        joined = peer_client.post("/api/hackathons/teams/join/",
                                  {"invite_code": created_team.data["invite_code"]}, format="json")
        self.assertEqual(joined.status_code, 201, joined.data)
        self.assertEqual(joined.data["selected_domains"][0]["id"], selected_id)
        lead_registrations = lead_client.get("/api/hackathon-registrations/")
        self.assertEqual(lead_registrations.status_code, 200)
        self.assertTrue(any(registration["selected_domains"][0]["id"] == selected_id
                            for registration in lead_registrations.data))
        removal = lead_client.patch("/api/hackathons/{}/".format(single_event["id"]),
                                    {"domains": ["Web Development"]}, format="json")
        self.assertEqual(removal.status_code, 200, removal.data)
        fixed_selection = one_client.get("/api/activity/").data["hackathons"][0]["selected_domains"]
        self.assertEqual([(domain["id"], domain["name"]) for domain in fixed_selection],
                         [(single_domain["id"], single_domain["name"])])

        archived = lead_client.patch("/api/hackathons/{}/".format(multi_created.data["id"]),
                                     {"domains": [domain["name"] for domain in multi_created.data["domains"] if domain["id"] != selected_id]},
                                     format="json")
        self.assertEqual(archived.status_code, 200, archived.data)
        self.assertEqual(len(archived.data["domains"]), 4)
        self.assertEqual(multi_client.get("/api/activity/").data["hackathons"][0]["selected_domains"][0]["id"], selected_id)
        rejected_archived = invalid_client.post("/api/hackathons/{}/teams/".format(multi_created.data["id"]),
                                                 {"name": "Archived domain", "selected_domain_ids": [selected_id]}, format="json")
        self.assertEqual(rejected_archived.status_code, 400)

    def test_published_hackathon_requires_unique_nonempty_domains(self):
        lead, lead_client = self.portal_user("domainruleslead", User.Role.LEAD)
        now = timezone.now()
        base = {"title": "Domain rules", "description": "Validation test.",
                "starts_at": now.isoformat(), "ends_at": (now + timedelta(days=1)).isoformat(),
                "problem_statement_reveal_at": now.isoformat(),
                "is_published": True}
        missing = lead_client.post("/api/hackathons/", base, format="json")
        self.assertEqual(missing.status_code, 400)
        duplicate = lead_client.post("/api/hackathons/", {**base, "domain_selection_mode": "multiple", "domains": ["Web", " web "]}, format="json")
        self.assertEqual(duplicate.status_code, 400)
        empty = lead_client.post("/api/hackathons/", {**base, "domains": [" "]}, format="json")
        self.assertEqual(empty.status_code, 400)
        too_few = lead_client.post("/api/hackathons/", {**base, "domain_selection_mode": "multiple", "domains": ["Web"]}, format="json")
        self.assertEqual(too_few.status_code, 400)

    def test_hackathon_rounds_must_follow_event_schedule_and_sequence(self):
        lead, lead_client = self.portal_user("schedulelead", User.Role.LEAD)
        now = timezone.now()
        response = lead_client.post(
            "/api/hackathons/",
            {
                "title": "Schedule validation",
                "description": "Validation only.",
                "starts_at": (now + timedelta(days=1)).isoformat(),
             "ends_at": (now + timedelta(days=4)).isoformat(), "domains": ["Open Innovation"],
                "rounds": [
                    {"name": "Round 1", "starts_at": (now + timedelta(days=2)).isoformat(),
                     "ends_at": (now + timedelta(days=2, hours=3)).isoformat(),
                     "submission_deadline": (now + timedelta(days=2, hours=2)).isoformat()},
                    {"name": "Round 2", "starts_at": (now + timedelta(days=1, hours=4)).isoformat(),
                     "ends_at": (now + timedelta(days=3)).isoformat(),
                     "submission_deadline": (now + timedelta(days=2, hours=20)).isoformat()},
                ],
            }, format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("rounds", response.data)

    def test_hackathon_banner_upload_is_saved_through_existing_api(self):
        lead, lead_client = self.portal_user("bannerlead", User.Role.LEAD)
        now = timezone.now()
        created = lead_client.post(
            "/api/hackathons/",
            {"title": "Banner challenge", "description": "Upload flow.",
             "domains": ["Artificial Intelligence"],
             "starts_at": (now + timedelta(days=1)).isoformat(),
             "ends_at": (now + timedelta(days=2)).isoformat()},
            format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        with TemporaryDirectory() as media_dir:
            with override_settings(MEDIA_ROOT=media_dir):
                response = lead_client.patch(
                    "/api/hackathons/{}/".format(created.data["id"]),
                    {"banner": SimpleUploadedFile("cover.png", b"image-bytes", content_type="image/png")},
                    format="multipart",
                )
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data["banner_download"], "/api/hackathons/{}/banner/".format(created.data["id"]))

    def test_structured_hackathon_draft_edit_and_publish_student_visibility(self):
        lead, lead_client = self.portal_user("workflowlead", User.Role.LEAD)
        student, student_client = self.portal_user("workflowstudent", User.Role.STUDENT)
        now = timezone.now()
        event_start = now + timedelta(days=2)
        rounds = []
        for index in range(3):
            start = event_start + timedelta(days=index)
            rounds.append({
                "name": "Challenge stage {}".format(index + 1),
                "starts_at": start.isoformat(),
                "ends_at": (start + timedelta(hours=5)).isoformat(),
                "submission_deadline": (start + timedelta(hours=4)).isoformat(),
                "description": "Work for stage {}".format(index + 1),
                "submission_instructions": "Upload your project files.",
                "allowed_file_types": [".pdf", ".docx"],
                "max_upload_mb": 5,
                "evaluation_criteria": [{"name": "Quality", "max_score": 100}],
            })
        created = lead_client.post(
            "/api/hackathons/",
            {"title": "Structured workflow", "short_description": "Three rounds",
             "description": "A draft event with structured round data.",
             "starts_at": event_start.isoformat(),
             "ends_at": (event_start + timedelta(days=4, hours=6)).isoformat(),
             "problem_statement_reveal_at": event_start.isoformat(),
             "registration_opens_at": (now + timedelta(hours=1)).isoformat(),
             "registration_deadline": (event_start - timedelta(hours=1)).isoformat(),
             "venue_or_mode": "Hybrid", "allow_teams": True, "allow_solo": False,
             "min_team_size": 2, "max_team_size": 5,
             "participant_requirements": "Bring a laptop.",
             "problem_statements": ["Build a campus assistant", "Improve accessibility"],
             "rounds": rounds, "is_published": False,
             "domain_selection_mode": "multiple", "domains": ["AI", "Web", "IoT"]}, format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(len(created.data["rounds"]), 3)
        self.assertFalse(created.data["is_published"])
        self.assertEqual(student_client.get("/api/hackathons/").data, [])

        edited = lead_client.patch(
            "/api/hackathons/{}/".format(created.data["id"]),
            {"rules": "Teams must submit original work."}, format="json",
        )
        self.assertEqual(edited.status_code, 200, edited.data)
        reopened = lead_client.get("/api/hackathons/{}/".format(created.data["id"]))
        self.assertEqual(len(reopened.data["rounds"]), 3)
        self.assertEqual(reopened.data["domain_selection_mode"], "multiple")
        self.assertEqual([domain["name"] for domain in reopened.data["domains"]], ["AI", "Web", "IoT"])
        self.assertEqual(reopened.data["problem_statements"], ["Build a campus assistant", "Improve accessibility"])
        self.assertEqual(reopened.data["rules"], "Teams must submit original work.")

        published = lead_client.patch(
            "/api/hackathons/{}/".format(created.data["id"]),
            {"is_published": True}, format="json",
        )
        self.assertEqual(published.status_code, 200, published.data)
        student_events = student_client.get("/api/hackathons/")
        self.assertEqual(student_events.status_code, 200)
        self.assertEqual(student_events.data[0]["id"], created.data["id"])


def csrf_headers(client):
    if "csrftoken" not in client.cookies:
        client.get("/api/auth/csrf/")
    return {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}
