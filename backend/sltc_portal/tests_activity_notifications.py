"""Activity notifications: every important update reaches the right students and leads."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from . import activity_notifications, push
from .attendance_models import BootcampAttendanceSession
from .course_models import CourseChatMessage, CourseTask, CourseTaskSubmission
from .models import (
    Announcement, Bootcamp, BootcampRegistration, Course, Enrollment, Hackathon, HackathonFeedbackForm,
    HackathonNotification, HackathonRegistration, MentoringRegistration, MentoringSession, Team,
    TeamMembership, TeamPayment, User,
)


class ActivityNotificationTests(TestCase):
    def setUp(self):
        self.lead = self.user("actlead", User.Role.LEAD)
        self.other_lead = self.user("actlead2", User.Role.LEAD)
        self.alice = self.user("actalice", User.Role.STUDENT, branch="CSE", year_of_study=2)
        self.bob = self.user("actbob", User.Role.STUDENT, branch="ECE", year_of_study=3)
        self.now = timezone.now()

    def user(self, username, role, **extra):
        return User.objects.create_user(
            username=username, email="{}@example.com".format(username), password="SafePass!2026",
            full_name=username.title(), role=role, **extra,
        )

    def inbox(self, user):
        return list(HackathonNotification.objects.filter(recipient=user).order_by("id"))

    def kinds(self, user):
        return [n.kind for n in self.inbox(user)]

    def bootcamp(self, **extra):
        values = dict(title="Web Bootcamp", description="Build things", created_by=self.lead,
                      starts_at=self.now + timedelta(days=3), ends_at=self.now + timedelta(days=4), is_published=True)
        values.update(extra)
        return Bootcamp.objects.create(**values)

    def course(self, **extra):
        values = dict(title="Python 101", description="Learn Python", created_by=self.lead, is_published=False,
                      eligible_branches=["CSE"])
        values.update(extra)
        return Course.objects.create(**values)

    # ---------------------------------------------------------------- students

    def test_new_published_content_reaches_students_not_its_author(self):
        self.bootcamp()
        self.assertEqual(self.kinds(self.alice), ["bootcamp:published"])
        self.assertEqual(self.kinds(self.bob), ["bootcamp:published"])
        self.assertEqual(self.inbox(self.lead), [])
        draft = self.bootcamp(title="Draft", is_published=False)
        self.assertEqual(len(self.inbox(self.alice)), 1)
        draft.is_published = True
        draft.save()
        self.assertEqual(len(self.inbox(self.alice)), 2)
        draft.description = "edited"
        draft.save()  # no change in publication -> no repeat
        self.assertEqual(len(self.inbox(self.alice)), 2)

    def test_course_publication_reaches_only_eligible_students(self):
        course = self.course()
        self.assertEqual(self.inbox(self.alice), [])
        course.is_published = True
        course.save()
        self.assertEqual(self.kinds(self.alice), ["course:published"])
        self.assertEqual(self.inbox(self.bob), [])  # ECE is not eligible

    def test_bootcamp_registration_flow_notifies_student_and_owning_lead(self):
        bootcamp = self.bootcamp()
        HackathonNotification.objects.all().delete()
        registration = BootcampRegistration.objects.create(user=self.alice, bootcamp=bootcamp, student_name="Alice A")
        self.assertEqual(self.kinds(self.alice), ["bootcamp:registered"])
        self.assertEqual(self.kinds(self.lead), ["bootcamp:new_registration"])
        self.assertIn("Alice A registered for Web Bootcamp", self.inbox(self.lead)[0].message)
        self.assertEqual(self.inbox(self.other_lead), [])  # only the bootcamp's own lead
        registration.status = BootcampRegistration.Status.APPROVED
        registration.save()
        self.assertEqual(self.kinds(self.alice)[-1], "bootcamp:approved")
        self.assertEqual(push.classify("bootcamp:approved", "", ""), "celebrate")
        bootcamp.starts_at = self.now + timedelta(days=5)
        bootcamp.save()
        self.assertEqual(self.kinds(self.alice)[-1], "bootcamp:schedule")
        BootcampAttendanceSession.objects.create(bootcamp=bootcamp, title="Day 1", session_date=self.now.date(), created_by=self.lead)
        latest = self.inbox(self.alice)[-1]
        self.assertEqual(latest.kind, "bootcamp:attendance")
        self.assertEqual(push.build_payload(latest.title, latest.message, latest.kind)["mood"], "urgent")

    def test_course_enrolment_task_review_and_chat(self):
        course = self.course(is_published=True)
        HackathonNotification.objects.all().delete()
        Enrollment.objects.create(user=self.alice, course=course)
        self.assertEqual(self.kinds(self.alice), ["course:enrolled"])
        self.assertEqual(self.kinds(self.lead), ["course:new_enrollment"])
        task = CourseTask.objects.create(course=course, title="Week 1", instructions="Do it", due_at=self.now + timedelta(days=2),
                                         created_by=self.lead, is_published=True)
        self.assertEqual(self.kinds(self.alice)[-1], "course:task")
        self.assertEqual(push.classify("course:task", "New task: Week 1", "Submit by 29 Dec"), "info")
        submission = CourseTaskSubmission.objects.create(task=task, student=self.alice, link="https://example.com/work")
        self.assertEqual(self.kinds(self.lead)[-1], "course:submission")
        submission.status = CourseTaskSubmission.Status.APPROVED
        submission.score = 9
        submission.save()
        self.assertEqual(self.kinds(self.alice)[-1], "course:task_approved")
        self.assertIn("9/10", self.inbox(self.alice)[-1].message)
        doubt = CourseChatMessage.objects.create(course=course, author=self.alice, body="How do loops work?", is_doubt=True)
        self.assertEqual(self.kinds(self.lead)[-1], "course:doubt")
        CourseChatMessage.objects.create(course=course, author=self.lead, parent=doubt, body="Like this.")
        self.assertEqual(self.kinds(self.alice)[-1], "course:reply")
        self.assertNotIn("course:reply", self.kinds(self.lead))  # never about your own message

    def test_feedback_form_and_mentoring(self):
        bootcamp = self.bootcamp()
        BootcampRegistration.objects.create(user=self.alice, bootcamp=bootcamp, status=BootcampRegistration.Status.APPROVED)
        form = HackathonFeedbackForm.objects.create(bootcamp=bootcamp, created_by=self.lead, title="Bootcamp feedback")
        self.assertNotIn("bootcamp:feedback", self.kinds(self.alice))  # still a draft
        form.status = HackathonFeedbackForm.Status.PUBLISHED
        form.save()
        self.assertEqual(self.kinds(self.alice)[-1], "bootcamp:feedback")
        self.assertNotIn("bootcamp:feedback", self.kinds(self.bob))  # not a participant
        session = MentoringSession.objects.create(title="Career talk", description="x", created_by=self.lead,
                                                  starts_at=self.now + timedelta(days=1), is_published=True)
        self.assertEqual(self.kinds(self.bob)[-1], "mentoring:published")
        MentoringRegistration.objects.create(user=self.bob, session=session)
        self.assertEqual(self.kinds(self.bob)[-1], "mentoring:registered")
        self.assertEqual(self.kinds(self.lead)[-1], "mentoring:new_registration")

    def test_team_payment_success_reaches_team_and_lead(self):
        hackathon = Hackathon.objects.create(title="HackFest", description="x", created_by=self.lead,
                                             starts_at=self.now + timedelta(days=5), ends_at=self.now + timedelta(days=6))
        team = Team.objects.create(hackathon=hackathon, name="Byte Me", leader=self.alice)
        TeamMembership.objects.create(team=team, hackathon=hackathon, user=self.alice)
        TeamMembership.objects.create(team=team, hackathon=hackathon, user=self.bob)
        HackathonRegistration.objects.create(user=self.alice, hackathon=hackathon, team=team, team_name="Byte Me")
        self.assertEqual(self.kinds(self.lead), ["hackathon:new_registration"])
        HackathonNotification.objects.all().delete()
        payment = TeamPayment.objects.create(hackathon=hackathon, team=team, paying_user=self.alice, fee_per_person=100,
                                             participant_count=2, amount_paise=20000)
        self.assertEqual(self.inbox(self.alice), [])
        payment.status = TeamPayment.Status.SUCCESSFUL
        payment.save()
        self.assertEqual(self.kinds(self.alice), ["hackathon:payment"])
        self.assertEqual(self.kinds(self.bob), ["hackathon:payment"])
        self.assertIn("₹200.00", self.inbox(self.lead)[0].message)

    def test_announcement_reaches_students_and_other_leads(self):
        client = APIClient()
        client.force_authenticate(self.lead)
        response = client.post("/api/announcements/", {"title": "Lab closed Friday", "body": "Maintenance.", "is_published": True}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.kinds(self.alice), ["announcement"])
        self.assertEqual(self.kinds(self.other_lead), ["announcement:published"])
        self.assertEqual(self.inbox(self.lead), [])

    def test_a_failing_notification_never_breaks_the_update(self):
        with mock.patch.object(activity_notifications, "notify", side_effect=RuntimeError("boom")):
            bootcamp = self.bootcamp(title="Still saved")
        self.assertTrue(Bootcamp.objects.filter(pk=bootcamp.pk).exists())

    # ------------------------------------------------------------------- inbox

    def test_inbox_is_personal_live_and_markable_for_both_roles(self):
        bootcamp = self.bootcamp()
        BootcampRegistration.objects.create(user=self.alice, bootcamp=bootcamp)
        for user, expected_tab in ((self.alice, "bootcamps"), (self.lead, "bootcamps")):
            client = APIClient()
            client.force_authenticate(user)
            data = client.get("/api/notifications/").data
            self.assertGreaterEqual(data["unread"], 1)
            self.assertEqual(data["latest_id"], data["items"][0]["id"])
            first = data["items"][0]
            self.assertEqual(first["tab"], expected_tab)
            self.assertIn(first["mood"], push.MOODS)
            self.assertTrue(first["emoji"] and first["line"])
            self.assertTrue(all(item["id"] in {n.id for n in self.inbox(user)} for item in data["items"]))
            one = client.post("/api/notifications/read/", {"ids": [first["id"]]}, format="json").data
            self.assertEqual(one["marked"], 1)
            everything = client.post("/api/notifications/read/", {}, format="json").data
            self.assertEqual(everything["unread"], 0)
        self.assertEqual(APIClient().get("/api/notifications/").status_code in (401, 403), True)
        client = APIClient()
        client.force_authenticate(self.bob)
        foreign = HackathonNotification.objects.create(recipient=self.alice, title="Private", message="Only for Alice")
        self.assertEqual(client.post("/api/notifications/read/", {"ids": [foreign.id]}, format="json").data["marked"], 0)
        foreign.refresh_from_db()
        self.assertFalse(foreign.is_read)  # bob cannot touch alice's notifications
        self.assertNotIn(foreign.id, [item["id"] for item in client.get("/api/notifications/").data["items"]])
        self.assertEqual(client.post("/api/notifications/read/", {"ids": "all"}, format="json").status_code, 400)
