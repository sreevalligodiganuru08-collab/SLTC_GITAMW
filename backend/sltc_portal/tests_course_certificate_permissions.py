"""Course certificates may be managed only by the course's creator, its instructor or a superuser.

Covers the course certificate endpoints and the general certificate endpoints a Lead could use
to reach the same records. Students keep access to their own published certificates.
"""
import shutil
from tempfile import mkdtemp

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import Certificate, Course, Enrollment, Hackathon, User

PASSWORD = "SafePass!2026"


class CourseCertificatePermissionTests(TestCase):
    def setUp(self):
        media_root = mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, True)
        override = override_settings(MEDIA_ROOT=media_root)
        override.enable()
        self.addCleanup(override.disable)
        self.creator = self.user("pcreator", User.Role.LEAD)
        self.instructor = self.user("pinstructor", User.Role.LEAD)
        self.unrelated = self.user("punrelated", User.Role.LEAD)
        self.superuser = self.user("psuper", User.Role.LEAD)
        self.superuser.is_superuser = True
        self.superuser.save(update_fields=["is_superuser"])
        self.student = self.user("pstudent", User.Role.STUDENT)
        self.other_student = self.user("pstudent2", User.Role.STUDENT)
        self.third_student = self.user("pstudent3", User.Role.STUDENT)
        self.course = Course.objects.create(
            title="Permission Course", description="Course", created_by=self.creator, instructor=self.instructor,
            is_published=True, eligible_branches=["CSE"], eligible_years=[2],
        )

    def user(self, username, role):
        return User.objects.create_user(
            username=username, email="{}@example.com".format(username), password=PASSWORD,
            full_name=username.title() + " Person", role=role, branch="CSE", year_of_study=2,
        )

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def issue(self, actor, learner, publish=False):
        response = self.client_for(actor).post(
            "/api/courses/{}/certificates/".format(self.course.id),
            {"user_ids": [learner.id], "publish": publish}, format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return Certificate.objects.get(course=self.course, recipient=learner, status__in=["draft", "published"])

    # ------------------------------------------------------------ course endpoints

    def test_managers_can_issue_list_publish_revoke_and_delete(self):
        for manager, learner in ((self.creator, self.student), (self.instructor, self.other_student), (self.superuser, self.third_student)):
            with self.subTest(manager=manager.username):
                client = self.client_for(manager)
                certificate = self.issue(manager, learner)
                listing = client.get("/api/courses/{}/certificates/".format(self.course.id))
                self.assertEqual(listing.status_code, 200)
                self.assertIn(certificate.certificate_id, [row["certificate_id"] for row in listing.data])
                url = "/api/course-certificates/{}/".format(certificate.id)
                self.assertEqual(client.patch(url, {"status": "published"}, format="json").status_code, 200)
                self.assertEqual(client.get(url + "download/").status_code, 200)
                self.assertEqual(client.patch(url, {"status": "revoked", "revoked_reason": "test"}, format="json").status_code, 200)
                draft = self.issue(manager, learner)
                self.assertEqual(client.delete("/api/course-certificates/{}/".format(draft.id)).status_code, 204)

    def test_unrelated_lead_cannot_manage_another_leads_course_certificates(self):
        draft = self.issue(self.creator, self.student)
        published = self.issue(self.creator, self.other_student, publish=True)
        client = self.client_for(self.unrelated)
        self.assertEqual(client.get("/api/courses/{}/certificates/".format(self.course.id)).status_code, 403)
        self.assertEqual(client.post(
            "/api/courses/{}/certificates/".format(self.course.id), {"user_ids": [self.third_student.id]}, format="json",
        ).status_code, 403)
        self.assertEqual(client.patch("/api/course-certificates/{}/".format(draft.id), {"status": "published"}, format="json").status_code, 404)
        self.assertEqual(client.patch("/api/course-certificates/{}/".format(published.id), {"status": "revoked"}, format="json").status_code, 404)
        self.assertEqual(client.delete("/api/course-certificates/{}/".format(draft.id)).status_code, 404)
        self.assertEqual(client.get("/api/course-certificates/{}/download/".format(published.id)).status_code, 404)
        # Nothing changed.
        draft.refresh_from_db()
        published.refresh_from_db()
        self.assertEqual((draft.status, published.status), ("draft", "published"))
        self.assertFalse(Certificate.objects.filter(recipient=self.third_student).exists())

    def test_unrelated_lead_is_also_refused_on_the_general_certificate_endpoints(self):
        draft = self.issue(self.creator, self.student)
        published = self.issue(self.creator, self.other_student, publish=True)
        client = self.client_for(self.unrelated)
        self.assertEqual(client.get("/api/certificates/{}/".format(draft.id)).status_code, 404)
        self.assertEqual(client.patch("/api/certificates/{}/".format(draft.id), {"status": "published"}, format="json").status_code, 404)
        self.assertEqual(client.patch("/api/certificates/{}/".format(draft.id), {"recipient_name": "Changed"}, format="json").status_code, 404)
        self.assertEqual(client.patch("/api/certificates/{}/".format(published.id), {"status": "revoked"}, format="json").status_code, 404)
        self.assertEqual(client.get("/api/general-certificates/{}/download/".format(published.id)).status_code, 404)
        self.assertNotIn(published.certificate_id, [row["certificate_id"] for row in client.get("/api/certificates/").data])
        draft.refresh_from_db()
        published.refresh_from_db()
        self.assertEqual((draft.status, draft.recipient_name, published.status), ("draft", self.student.full_name, "published"))
        # The course's own managers still can, through the same endpoints.
        instructor = self.client_for(self.instructor)
        self.assertEqual(instructor.get("/api/certificates/{}/".format(draft.id)).status_code, 200)
        self.assertEqual(instructor.get("/api/general-certificates/{}/download/".format(published.id)).status_code, 200)
        self.assertEqual(instructor.patch("/api/certificates/{}/".format(draft.id), {"status": "published"}, format="json").status_code, 200)

    def test_students_keep_access_to_their_own_published_certificates_only(self):
        draft = self.issue(self.creator, self.student)
        published = self.issue(self.creator, self.other_student, publish=True)
        Enrollment.objects.get_or_create(user=self.other_student, course=self.course)
        owner = self.client_for(self.other_student)
        self.assertEqual(owner.get("/api/course-certificates/{}/download/".format(published.id)).status_code, 200)
        self.assertEqual(owner.get("/api/general-certificates/{}/download/".format(published.id)).status_code, 200)
        self.assertEqual(owner.get("/api/certificates/{}/".format(published.id)).status_code, 200)
        self.assertIn(published.certificate_id, [row["certificate_id"] for row in owner.get("/api/certificates/").data])
        # Not someone else's, not a draft, and no management actions.
        self.assertEqual(owner.get("/api/course-certificates/{}/download/".format(draft.id)).status_code, 404)
        stranger = self.client_for(self.third_student)
        self.assertEqual(stranger.get("/api/course-certificates/{}/download/".format(published.id)).status_code, 404)
        self.assertEqual(owner.patch("/api/course-certificates/{}/".format(published.id), {"status": "revoked"}, format="json").status_code, 403)
        self.assertEqual(owner.delete("/api/course-certificates/{}/".format(draft.id)).status_code, 403)
        self.assertEqual(owner.post(
            "/api/courses/{}/certificates/".format(self.course.id), {"user_ids": [self.other_student.id]}, format="json",
        ).status_code, 403)
        self.assertEqual(owner.patch("/api/certificates/{}/".format(published.id), {"status": "revoked"}, format="json").status_code, 400)
        published.refresh_from_db()
        self.assertEqual(published.status, "published")

    def test_losing_the_instructor_role_removes_access(self):
        certificate = self.issue(self.instructor, self.student, publish=True)
        self.course.instructor = None
        self.course.save(update_fields=["instructor"])
        client = self.client_for(self.instructor)
        self.assertEqual(client.get("/api/course-certificates/{}/download/".format(certificate.id)).status_code, 404)
        self.assertEqual(client.patch("/api/course-certificates/{}/".format(certificate.id), {"status": "revoked"}, format="json").status_code, 404)
        self.assertEqual(self.client_for(self.creator).get("/api/course-certificates/{}/download/".format(certificate.id)).status_code, 200)

    # ------------------------------------------------------------ other certificate kinds unchanged

    def test_hackathon_certificate_rules_are_unchanged(self):
        from datetime import timedelta

        from django.utils import timezone

        now = timezone.now()
        hackathon = Hackathon.objects.create(
            title="Rules Hackathon", description="Hackathon", created_by=self.creator, is_published=True,
            registration_opens_at=now - timedelta(days=5),
            starts_at=now - timedelta(days=2), ends_at=now - timedelta(days=1),
        )
        certificate = Certificate.objects.create(
            certificate_id="SLTC-202601-HACKRULES1", recipient=self.student, recipient_name=self.student.full_name,
            certificate_type="Participation", event_name=hackathon.title, title="Participation",
            hackathon=hackathon, status=Certificate.Status.DRAFT, created_by=self.creator,
        )
        refused = self.client_for(self.unrelated).patch("/api/certificates/{}/".format(certificate.id), {"status": "published"}, format="json")
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(self.client_for(self.unrelated).get("/api/general-certificates/{}/download/".format(certificate.id)).status_code, 404)
        allowed = self.client_for(self.creator).patch("/api/certificates/{}/".format(certificate.id), {"status": "published"}, format="json")
        self.assertEqual(allowed.status_code, 200, allowed.data)
