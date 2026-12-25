"""The shared dynamic feedback forms, as used by bootcamps and courses.

Hackathon feedback keeps its own suite in test_feedback.py; these tests cover the event
targets added for bootcamps and courses, the dropdown type, resubmission, reopening,
CSV export, and that forms stay tied to the right event.
"""

import csv
import io
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (
    Bootcamp, BootcampRegistration, Course, HackathonFeedbackForm, HackathonFeedbackResponse, User,
)


def make_user(username, role=User.Role.STUDENT, **extra):
    user = User.objects.create_user(
        username=username, email="{}@example.com".format(username), password="SafePass!2026",
        full_name=username.title(), role=role, **extra,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


class BootcampFeedbackFormTests(TestCase):
    def setUp(self):
        now = timezone.now()
        self.lead, self.lead_client = make_user("bootlead", User.Role.LEAD)
        self.other_lead, self.other_lead_client = make_user("otherbootlead", User.Role.LEAD)
        self.bootcamp = Bootcamp.objects.create(
            title="Web Bootcamp", description="Hands-on.", created_by=self.lead, is_published=True,
            starts_at=now - timedelta(days=2), ends_at=now - timedelta(days=1),
        )
        self.student, self.student_client = make_user("approvedstudent")
        self.pending, self.pending_client = make_user("pendingstudent")
        BootcampRegistration.objects.create(
            user=self.student, bootcamp=self.bootcamp, status=BootcampRegistration.Status.APPROVED, department="CSE",
        )
        BootcampRegistration.objects.create(user=self.pending, bootcamp=self.bootcamp)
        self.base = "/api/bootcamps/{}/feedback/".format(self.bootcamp.id)

    def create_form(self):
        response = self.lead_client.post(self.base, {}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def save_questions(self, form, questions, **fields):
        response = self.lead_client.patch(self.base, dict(
            title=form["title"], welcome_message=form["welcome_message"], questions=questions, **fields
        ), format="json")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def publish(self):
        response = self.lead_client.post(self.base + "publish/", {}, format="json")
        self.assertEqual(response.status_code, 200, response.data)

    def test_lead_creates_default_form_tied_to_the_bootcamp(self):
        form = self.create_form()
        self.assertEqual(form["bootcamp"], self.bootcamp.id)
        self.assertIsNone(form["hackathon"])
        self.assertEqual(form["status"], "draft")
        self.assertGreaterEqual(len(form["questions"]), 5)
        self.assertEqual(self.lead_client.post(self.base, {}, format="json").status_code, 200)  # idempotent
        self.assertEqual(HackathonFeedbackForm.objects.filter(bootcamp=self.bootcamp).count(), 1)

    def test_only_the_bootcamp_creator_manages_its_form(self):
        self.assertEqual(self.other_lead_client.post(self.base, {}, format="json").status_code, 403)
        self.create_form()
        self.assertEqual(self.other_lead_client.get(self.base + "responses/").status_code, 403)
        self.assertEqual(self.student_client.get(self.base).status_code, 403)

    def test_question_types_validation_and_dropdown(self):
        form = self.create_form()
        bad = self.lead_client.patch(self.base, {"questions": [
            {"text": "Pick one", "answer_type": "dropdown", "options": ["Only"]},
        ]}, format="json")
        self.assertEqual(bad.status_code, 400)
        saved = self.save_questions(form, [
            {"text": "Your track", "answer_type": "dropdown", "options": ["Frontend", "Backend"], "is_required": True},
            {"text": "Topics you liked", "answer_type": "multiple_choice", "options": ["HTML", "CSS", "JS"], "is_required": False},
            {"text": "Rate the venue", "answer_type": "rating", "is_required": True},
            {"text": "One word", "answer_type": "short_answer", "is_required": False},
        ], allow_resubmission=False)
        self.assertEqual([q["answer_type"] for q in saved["questions"]], ["dropdown", "multiple_choice", "rating", "short_answer"])
        self.publish()
        questions = self.student_client.get(self.base + "respond/").data["form"]["questions"]
        ids = {q["text"]: q["id"] for q in questions}
        answers = lambda track, rating: {"answers": [
            {"question_id": ids["Your track"], "value": track},
            {"question_id": ids["Rate the venue"], "value": rating},
        ]}
        self.assertEqual(self.student_client.post(self.base + "respond/", answers("Design", 4), format="json").status_code, 400)
        self.assertEqual(self.student_client.post(self.base + "respond/", answers("Backend", 9), format="json").status_code, 400)
        missing = self.student_client.post(self.base + "respond/", {"answers": [
            {"question_id": ids["Your track"], "value": "Backend"}]}, format="json")
        self.assertEqual(missing.status_code, 400)
        self.assertIn("required", str(missing.data).lower())
        ok = self.student_client.post(self.base + "respond/", answers("Backend", 4), format="json")
        self.assertEqual(ok.status_code, 201, ok.data)

    def test_student_access_follows_registration_and_form_status(self):
        form = self.create_form()
        self.assertEqual(self.student_client.get(self.base + "respond/").data, {"available": False, "status": "draft"})
        self.assertEqual(self.pending_client.get(self.base + "respond/").status_code, 403)
        outsider, outsider_client = make_user("outsider")
        self.assertEqual(outsider_client.get(self.base + "respond/").status_code, 403)
        self.publish()
        body = self.student_client.get(self.base + "respond/").data
        self.assertTrue(body["available"])
        self.assertTrue(body["can_submit"])
        self.assertEqual(len(body["form"]["questions"]), len(form["questions"]))
        self.assertNotIn("form", self.lead_client.get(self.base + "respond/").data or {})  # leads cannot answer

    def test_duplicate_submission_is_rejected_unless_resubmission_is_allowed(self):
        form = self.create_form()
        self.publish()
        questions = self.student_client.get(self.base + "respond/").data["form"]["questions"]

        def answers(rating):
            return {"answers": [
                {"question_id": q["id"], "value": rating if q["answer_type"] == "rating" else (
                    q["options"][0] if q["options"] else "Good")}
                for q in questions
            ]}

        self.assertEqual(self.student_client.post(self.base + "respond/", answers(5), format="json").status_code, 201)
        duplicate = self.student_client.post(self.base + "respond/", answers(3), format="json")
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("already submitted", duplicate.data["detail"])
        self.assertFalse(self.student_client.get(self.base + "respond/").data["can_submit"])

        self.save_questions(form, [
            {k: q[k] for k in ("id", "text", "answer_type", "options", "is_required")} for q in questions
        ], allow_resubmission=True)
        resubmitted = self.student_client.post(self.base + "respond/", answers(2), format="json")
        self.assertEqual(resubmitted.status_code, 200, resubmitted.data)
        self.assertEqual(HackathonFeedbackResponse.objects.filter(form__bootcamp=self.bootcamp).count(), 1)
        response = HackathonFeedbackResponse.objects.get(form__bootcamp=self.bootcamp)
        self.assertIsNotNone(response.updated_at)
        self.assertEqual(response.answers.count(), len(questions))
        self.assertIn(2, [answer.value for answer in response.answers.all()])

    def test_close_reopen_and_lead_review(self):
        self.create_form()
        self.publish()
        questions = self.student_client.get(self.base + "respond/").data["form"]["questions"]
        payload = {"answers": [
            {"question_id": q["id"], "value": 4 if q["answer_type"] == "rating" else (q["options"][1] if q["options"] else "=SUM(A1)")}
            for q in questions
        ]}
        self.assertEqual(self.lead_client.post(self.base + "close/", {}, format="json").status_code, 200)
        closed = self.student_client.post(self.base + "respond/", payload, format="json")
        self.assertEqual(closed.status_code, 400)
        self.assertFalse(self.student_client.get(self.base + "respond/").data["can_submit"])
        self.assertEqual(self.lead_client.post(self.base + "reopen/", {}, format="json").status_code, 200)
        self.assertEqual(self.student_client.post(self.base + "respond/", payload, format="json").status_code, 201)

        table = self.lead_client.get(self.base + "responses/").data
        self.assertEqual(table["total_registrations"], 1)  # only approved participants are expected
        self.assertEqual(table["submitted_count"], 1)
        self.assertEqual(table["group_label"], "Department")
        row = table["results"][0]
        self.assertEqual(row["team_name"], "CSE")
        detail = self.lead_client.get(self.base + "responses/{}/".format(row["response_id"])).data
        self.assertEqual([a["question_text"] for a in detail["answers"]], [q["text"] for q in questions])

        export = self.lead_client.get(self.base + "responses/export/")
        self.assertEqual(export.status_code, 200)
        rows = list(csv.reader(io.StringIO(export.content.decode("utf-8"))))
        self.assertEqual(rows[0][:3], ["Student", "Username", "Department"])
        self.assertEqual(len(rows), 2)
        self.assertIn("'=SUM(A1)", rows[1])  # formula-like answers are neutralised
        self.assertEqual(self.other_lead_client.get(self.base + "responses/export/").status_code, 403)

    def test_a_form_belongs_to_exactly_one_event(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            HackathonFeedbackForm.objects.create(created_by=self.lead, title="Orphan")


class CourseFeedbackFormTests(TestCase):
    def setUp(self):
        self.lead, self.lead_client = make_user("courselead", User.Role.LEAD)
        self.student, self.student_client = make_user("cse3", branch="CSE", year_of_study=3)
        self.outsider, self.outsider_client = make_user("ece2", branch="ECE", year_of_study=2)
        self.course = Course.objects.create(
            title="Python Basics", description="Intro.", created_by=self.lead, is_published=True,
            eligible_branches=["CSE"], eligible_years=[3],
        )
        self.base = "/api/courses/{}/feedback-form/".format(self.course.id)

    def test_course_form_respects_branch_and_year_access_and_counts_in_progress(self):
        form = self.lead_client.post(self.base, {}, format="json").data
        self.assertEqual(form["course"], self.course.id)
        self.assertEqual(self.lead_client.post(self.base + "publish/", {}, format="json").status_code, 200)
        self.assertEqual(self.outsider_client.get(self.base + "respond/").status_code, 403)
        questions = self.student_client.get(self.base + "respond/").data["form"]["questions"]
        payload = {"answers": [
            {"question_id": q["id"], "value": 5 if q["answer_type"] == "rating" else (q["options"][0] if q["options"] else "")}
            for q in questions
        ]}
        self.assertEqual(self.student_client.post(self.base + "respond/", payload, format="json").status_code, 201)
        table = self.lead_client.get(self.base + "responses/").data
        self.assertEqual((table["total_registrations"], table["submitted_count"]), (1, 1))

        progress = self.lead_client.get("/api/courses/{}/progress/".format(self.course.id))
        self.assertEqual(progress.status_code, 200, progress.data)
        rows = progress.data["learners"] if "learners" in progress.data else progress.data["rows"]
        self.assertTrue(next(row for row in rows if row["student"]["id"] == self.student.id)["feedback_submitted"])

    def test_forms_for_different_events_are_kept_apart(self):
        bootcamp = Bootcamp.objects.create(
            title="Other", description=".", created_by=self.lead, is_published=True,
            starts_at=timezone.now(), ends_at=timezone.now() + timedelta(days=1),
        )
        self.lead_client.post(self.base, {}, format="json")
        self.lead_client.post("/api/bootcamps/{}/feedback/".format(bootcamp.id), {}, format="json")
        self.assertEqual(HackathonFeedbackForm.objects.get(course=self.course).bootcamp_id, None)
        self.assertEqual(HackathonFeedbackForm.objects.get(bootcamp=bootcamp).course_id, None)
        self.assertEqual(self.lead_client.get("/api/hackathons/999999/feedback/").status_code, 404)
        self.assertEqual(self.lead_client.get("/api/unknownkind/1/feedback/").status_code, 404)
