from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (
    Hackathon,
    HackathonFeedbackAnswer,
    HackathonFeedbackForm,
    HackathonFeedbackQuestion,
    HackathonFeedbackResponse,
    HackathonRegistration,
    User,
)


class HackathonFeedbackApiTests(TestCase):
    def setUp(self):
        now = timezone.now()
        self.lead = User.objects.create_user(
            username="feedbacklead",
            email="feedbacklead@example.com",
            password="SafePass!2026",
            full_name="Feedback Lead",
            role=User.Role.LEAD,
        )
        self.other_lead = User.objects.create_user(
            username="otherlead",
            email="otherlead@example.com",
            password="SafePass!2026",
            full_name="Other Lead",
            role=User.Role.LEAD,
        )
        self.student = User.objects.create_user(
            username="feedbackstudent",
            email="feedbackstudent@example.com",
            password="SafePass!2026",
            full_name="Feedback Student",
            role=User.Role.STUDENT,
        )
        self.hackathon = Hackathon.objects.create(
            title="Feedback Test Hackathon",
            description="An event used by feedback API tests.",
            starts_at=now,
            ends_at=now + timedelta(days=1),
            created_by=self.lead,
            is_published=True,
        )
        self.registration = HackathonRegistration.objects.create(
            hackathon=self.hackathon,
            user=self.student,
            team_name="Solo",
            payment_status=HackathonRegistration.PaymentStatus.CONFIRMED,
        )
        self.lead_client = self.client_for(self.lead)
        self.other_lead_client = self.client_for(self.other_lead)
        self.student_client = self.client_for(self.student)

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def endpoint(self, suffix=""):
        base = "/api/hackathons/{}/feedback/".format(self.hackathon.id)
        return base + "{}/".format(suffix.strip("/")) if suffix else base

    def create_form_with_all_types(self):
        form = HackathonFeedbackForm.objects.create(
            hackathon=self.hackathon,
            created_by=self.lead,
            status=HackathonFeedbackForm.Status.PUBLISHED,
        )
        questions = [
            (HackathonFeedbackQuestion.AnswerType.SHORT_ANSWER, []),
            (HackathonFeedbackQuestion.AnswerType.LONG_ANSWER, []),
            (HackathonFeedbackQuestion.AnswerType.SINGLE_CHOICE, ["A", "B"]),
            (HackathonFeedbackQuestion.AnswerType.MULTIPLE_CHOICE, ["X", "Y"]),
            (HackathonFeedbackQuestion.AnswerType.RATING, []),
            (HackathonFeedbackQuestion.AnswerType.YES_NO, []),
            (HackathonFeedbackQuestion.AnswerType.EMOJI_RATING, []),
        ]
        return form, [
            HackathonFeedbackQuestion.objects.create(
                form=form,
                text="Question {}".format(index + 1),
                answer_type=answer_type,
                options=options,
                is_required=True,
                order=index,
            )
            for index, (answer_type, options) in enumerate(questions)
        ]

    def test_lead_can_create_publish_and_close_an_event_specific_form(self):
        response = self.lead_client.post(
            self.endpoint(), {}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(len(response.data["questions"]), 8)
        self.assertEqual(
            response.data["questions"][7]["options"],
            ["Definitely", "Maybe", "No"],
        )
        self.assertEqual(response.data["status"], HackathonFeedbackForm.Status.DRAFT)

        self.assertEqual(
            self.student_client.get(self.endpoint("respond")).data["status"],
            HackathonFeedbackForm.Status.DRAFT,
        )
        publish = self.lead_client.post(
            self.endpoint("publish"), {}, format="json"
        )
        self.assertEqual(publish.status_code, 200, publish.data)
        self.assertEqual(publish.data["status"], HackathonFeedbackForm.Status.PUBLISHED)
        student_form = self.student_client.get(self.endpoint("respond"))
        self.assertEqual(student_form.status_code, 200)
        self.assertTrue(student_form.data["available"])
        self.assertEqual(len(student_form.data["form"]["questions"]), 8)
        self.assertEqual(
            student_form.data["form"]["questions"][7]["options"],
            ["Definitely", "Maybe", "No"],
        )

        close = self.lead_client.post(self.endpoint("close"), {}, format="json")
        self.assertEqual(close.status_code, 200, close.data)
        self.assertEqual(close.data["status"], HackathonFeedbackForm.Status.CLOSED)
        self.assertEqual(
            self.student_client.get(self.endpoint("respond")).data["status"],
            HackathonFeedbackForm.Status.CLOSED,
        )

    def test_only_hackathon_owner_can_manage_feedback(self):
        response = self.other_lead_client.post(
            self.endpoint(), {}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(HackathonFeedbackForm.objects.filter(
            hackathon=self.hackathon
        ).exists())

    def test_submission_validates_all_answer_types_and_preserves_snapshots(self):
        form, questions = self.create_form_with_all_types()
        invalid = self.student_client.post(
            self.endpoint("respond"),
            {"answers": [
                {"question_id": question.id, "value": value}
                for question, value in zip(
                    questions,
                    ["Short", "Long", "A", ["X"], 6, True, "😊"],
                )
            ]},
            format="json",
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(HackathonFeedbackResponse.objects.count(), 0)

        values = ["Short", "Long response", "A", ["X", "Y"], 4, False, "🤩"]
        response = self.student_client.post(
            self.endpoint("respond"),
            {"answers": [
                {"question_id": question.id, "value": value}
                for question, value in zip(questions, values)
            ]},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        feedback_response = HackathonFeedbackResponse.objects.get(form=form)
        self.assertEqual(feedback_response.answers.count(), 7)
        self.assertEqual(
            list(feedback_response.answers.order_by("id").values_list("value", flat=True)),
            values,
        )
        stats = self.lead_client.get(self.endpoint("responses"))
        self.assertEqual(stats.status_code, 200, stats.data)
        rating = next(
            item for item in stats.data["analytics"]
            if item["answer_type"] == HackathonFeedbackQuestion.AnswerType.RATING
        )
        self.assertEqual(rating["average_rating"], 4)
        self.assertEqual(stats.data["submitted_count"], 1)

        questions[0].text = "Updated after submission"
        questions[0].save(update_fields=["text"])
        detail = self.lead_client.get(
            self.endpoint("responses/{}".format(feedback_response.id))
        )
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail.data["answers"][0]["question_text"], "Question 1")
        self.assertEqual(detail.data["answers"][0]["value"], "Short")

    def test_duplicate_private_and_cross_hackathon_access_are_blocked(self):
        form, questions = self.create_form_with_all_types()
        values = ["Short", "Long response", "A", ["X"], 3, True, "😊"]
        payload = {"answers": [
            {"question_id": question.id, "value": value}
            for question, value in zip(questions, values)
        ]}
        first = self.student_client.post(
            self.endpoint("respond"), payload, format="json"
        )
        self.assertEqual(first.status_code, 201, first.data)
        duplicate = self.student_client.post(
            self.endpoint("respond"), payload, format="json"
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(form.responses.count(), 1)

        self.assertEqual(
            self.student_client.get(self.endpoint("responses")).status_code,
            403,
        )
        second_hackathon = Hackathon.objects.create(
            title="Another Event",
            description="Separate event",
            starts_at=timezone.now(),
            ends_at=timezone.now() + timedelta(days=1),
            created_by=self.lead,
            is_published=True,
        )
        other_event_detail = self.lead_client.get(
            "/api/hackathons/{}/feedback/responses/{}/".format(
                second_hackathon.id, form.responses.get().id
            )
        )
        self.assertEqual(other_event_detail.status_code, 404)

    def test_only_confirmed_registered_students_can_submit(self):
        self.create_form_with_all_types()
        unregistered = User.objects.create_user(
            username="unregistered",
            email="unregistered@example.com",
            password="SafePass!2026",
            full_name="Unregistered",
            role=User.Role.STUDENT,
        )
        response = self.client_for(unregistered).get(self.endpoint("respond"))
        self.assertEqual(response.status_code, 404)

        self.registration.payment_status = HackathonRegistration.PaymentStatus.AWAITING_PAYMENT
        self.registration.save(update_fields=["payment_status"])
        response = self.student_client.get(self.endpoint("respond"))
        self.assertEqual(response.status_code, 404)
