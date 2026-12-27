"""A course certificate marks the learner completed; revoking it (or deleting the draft) reopens the course."""

from io import StringIO

from django.core.management import call_command

from .models import Certificate, Enrollment
from .test_courses import CourseModuleTestCase


class CourseCompletionFollowsCertificateTests(CourseModuleTestCase):
    def generate(self, course, *users):
        response = self.lead_client.post(
            "/api/courses/{}/certificates/".format(course["id"]), {"user_ids": [u.id for u in users]}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        return {row["recipient"]: row for row in response.data["created"]}

    def status_of(self, course, user):
        return Enrollment.objects.get(course_id=course["id"], user=user).status

    def student_card(self, course):
        rows = self.student_client.get("/api/courses/").data
        rows = rows.get("results", rows) if isinstance(rows, dict) else rows
        return next(row for row in rows if row["id"] == course["id"])

    def test_revoking_the_course_certificate_reopens_the_course(self):
        course = self.create_course()
        self.student_client.post("/api/courses/{}/enroll/".format(course["id"]))
        mine = self.generate(course, self.student)[self.student.id]
        self.lead_client.patch("/api/course-certificates/{}/".format(mine["id"]), {"status": "published"}, format="json")
        self.assertEqual(self.status_of(course, self.student), "completed")
        self.assertEqual(self.student_card(course)["enrollment"]["status"], "completed")

        revoked = self.lead_client.patch(
            "/api/course-certificates/{}/".format(mine["id"]), {"status": "revoked", "revoked_reason": "Issued in error"},
            format="json",
        )
        self.assertEqual(revoked.status_code, 200, revoked.data)
        self.assertEqual(self.status_of(course, self.student), "ongoing")
        self.assertEqual(self.student_card(course)["enrollment"]["status"], "ongoing")

        # A new certificate completes the course again.
        again = self.generate(course, self.student)[self.student.id]
        self.assertEqual(self.status_of(course, self.student), "completed")
        self.assertNotEqual(again["id"], mine["id"])

    def test_revoking_from_the_general_certificates_page_also_reopens(self):
        course = self.create_course()
        mine = self.generate(course, self.student)[self.student.id]
        self.lead_client.patch("/api/course-certificates/{}/".format(mine["id"]), {"status": "published"}, format="json")
        response = self.lead_client.patch(
            "/api/certificates/{}/".format(mine["id"]), {"status": "revoked", "revoked_reason": "Wrong person"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(Certificate.objects.get(pk=mine["id"]).status, "revoked")
        self.assertEqual(self.status_of(course, self.student), "ongoing")

    def test_deleting_a_draft_reopens_but_another_valid_certificate_keeps_completion(self):
        course = self.create_course()
        drafts = self.generate(course, self.student, self.peer)
        self.assertEqual(self.lead_client.delete("/api/course-certificates/{}/".format(drafts[self.peer.id]["id"])).status_code, 204)
        self.assertEqual(self.status_of(course, self.peer), "ongoing")
        self.assertEqual(self.status_of(course, self.student), "completed")

        # A stray older revoked certificate must not undo a completion backed by a valid one.
        Certificate.objects.filter(pk=drafts[self.student.id]["id"]).update(status=Certificate.Status.PUBLISHED)
        old = Certificate.objects.get(pk=drafts[self.student.id]["id"])
        old.pk = None
        old.certificate_id = old.certificate_id + "X"
        old.status = Certificate.Status.REVOKED
        old.save()
        from .views import reopen_course_completion
        self.assertFalse(reopen_course_completion(old))
        self.assertEqual(self.status_of(course, self.student), "completed")

    def test_repair_command_is_a_dry_run_unless_applied(self):
        course = self.create_course()
        mine = self.generate(course, self.student)[self.student.id]
        # The state left behind before the fix: completed, with only a revoked certificate.
        Certificate.objects.filter(pk=mine["id"]).update(status=Certificate.Status.REVOKED)
        out = StringIO()
        call_command("reopen_revoked_course_completions", stdout=out)
        self.assertIn("Dry run: 1", out.getvalue())
        self.assertEqual(self.status_of(course, self.student), "completed")
        call_command("reopen_revoked_course_completions", "--apply", stdout=StringIO())
        self.assertEqual(self.status_of(course, self.student), "ongoing")

    def test_lead_marked_completion_without_certificate_is_untouched(self):
        course = self.create_course()
        self.student_client.post("/api/courses/{}/enroll/".format(course["id"]))
        self.lead_client.patch(
            "/api/courses/{}/learners/{}/status/".format(course["id"], self.student.id), {"status": "completed"}, format="json"
        )
        call_command("reopen_revoked_course_completions", "--apply", stdout=StringIO())
        self.assertEqual(self.status_of(course, self.student), "completed")
