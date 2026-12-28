"""Tests for the Courses module: access control, curriculum, timetable, chat, tests,
weekly tasks, progress, feedback and course completion certificates."""

import shutil
import tempfile
from datetime import timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from .course_models import CourseTask, CourseTest, CourseTestAttempt
from .models import Certificate, Course, Enrollment, User

PNG_BYTES = None


def png_upload(name="screenshot.png"):
    global PNG_BYTES
    if PNG_BYTES is None:
        buffer = BytesIO()
        Image.new("RGB", (8, 8), "#102a52").save(buffer, format="PNG")
        PNG_BYTES = buffer.getvalue()
    return SimpleUploadedFile(name, PNG_BYTES, content_type="image/png")


def pdf_upload(name="notes.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4\n% course notes\n", content_type="application/pdf")


class CourseModuleTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media = tempfile.mkdtemp()
        cls._media_override = override_settings(MEDIA_ROOT=cls._media)
        cls._media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._media_override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)
        super().tearDownClass()

    def make_user(self, username, role=User.Role.STUDENT, branch="", year=None):
        user = User.objects.create_user(
            username=username, email="{}@example.com".format(username), password="SafePass!2026",
            full_name=username.title(), role=role, branch=branch, year_of_study=year,
        )
        client = APIClient()
        client.force_authenticate(user=user)
        return user, client

    def setUp(self):
        self.lead, self.lead_client = self.make_user("instructor", role=User.Role.LEAD)
        self.student, self.student_client = self.make_user("aiml3", branch="CSE (AI&ML)", year=3)
        self.peer, self.peer_client = self.make_user("aiml3peer", branch="CSE (AI&ML)", year=3)
        self.outsider, self.outsider_client = self.make_user("ece2", branch="ECE", year=2)

    def create_course(self, **overrides):
        payload = {
            "title": "Applied Machine Learning",
            "short_description": "Hands-on ML for third years.",
            "description": "Build, evaluate and ship machine learning models.",
            "eligible_branches": ["CSE (AI&ML)"],
            "eligible_years": [3],
            "is_published": True,
        }
        payload.update(overrides)
        response = self.lead_client.post("/api/courses/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data


class CourseAccessControlTests(CourseModuleTestCase):
    def test_students_only_see_courses_assigned_to_their_branch_and_year(self):
        course = self.create_course()
        self.create_course(title="Draft course", is_published=False, eligible_branches=[], eligible_years=[])

        listing = self.student_client.get("/api/courses/")
        self.assertEqual([item["id"] for item in listing.data], [course["id"]])
        self.assertEqual(self.outsider_client.get("/api/courses/").data, [])
        self.assertEqual(self.outsider_client.get("/api/courses/{}/".format(course["id"])).status_code, 403)
        self.assertEqual(self.outsider_client.post("/api/courses/{}/enroll/".format(course["id"])).status_code, 403)
        self.assertEqual(self.outsider_client.get("/api/courses/{}/modules/".format(course["id"])).status_code, 403)

        lead_listing = self.lead_client.get("/api/courses/")
        self.assertEqual(len(lead_listing.data), 2)
        managed = next(item for item in lead_listing.data if item["id"] == course["id"])
        self.assertEqual(managed["stats"]["learners"], 2)
        self.assertEqual(managed["instructor_detail"]["id"], self.lead.id)

    def test_branch_and_year_are_confirmed_once_and_only_leads_can_correct_them(self):
        course = self.create_course(eligible_branches=[], eligible_years=[])
        newcomer, client = self.make_user("newcomer")
        self.assertEqual(client.get("/api/courses/").data, [])
        self.assertEqual(client.post("/api/courses/{}/enroll/".format(course["id"])).status_code, 403)

        access = client.get("/api/courses/access/")
        self.assertFalse(access.data["profile"]["is_confirmed"])
        self.assertIn("CSE (AI&ML)", access.data["branches"])

        invalid = client.post("/api/courses/access/", {"branch": "MBA", "year_of_study": 2}, format="json")
        self.assertEqual(invalid.status_code, 400)
        confirmed = client.post(
            "/api/courses/access/", {"branch": "EEE", "year_of_study": 2, "roll_number": "24ab1a0201"}, format="json"
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.assertEqual(confirmed.data["profile"]["roll_number"], "24AB1A0201")
        # Session authentication reloads the user per request; mirror that for the forced test client.
        newcomer.refresh_from_db()
        client.force_authenticate(user=newcomer)
        self.assertEqual(len(client.get("/api/courses/").data), 1)

        again = client.post("/api/courses/access/", {"branch": "CSE", "year_of_study": 4}, format="json")
        self.assertEqual(again.status_code, 400)
        newcomer.refresh_from_db()
        self.assertEqual((newcomer.branch, newcomer.year_of_study), ("EEE", 2))

        self.assertEqual(
            client.patch("/api/course-learners/{}/access/".format(newcomer.id), {"year_of_study": 3}, format="json").status_code,
            403,
        )
        corrected = self.lead_client.patch(
            "/api/course-learners/{}/access/".format(newcomer.id), {"year_of_study": 3}, format="json"
        )
        self.assertEqual(corrected.status_code, 200, corrected.data)
        newcomer.refresh_from_db()
        self.assertEqual((newcomer.branch, newcomer.year_of_study), ("EEE", 3))
        found = self.lead_client.get("/api/course-learners/?search=24AB1A")
        self.assertEqual([row["id"] for row in found.data], [newcomer.id])

    def test_students_cannot_manage_courses_or_mark_their_own_completion(self):
        course = self.create_course()
        self.assertEqual(
            self.student_client.post("/api/courses/", {"title": "x", "description": "y"}, format="json").status_code, 403
        )
        self.assertEqual(
            self.student_client.patch("/api/courses/{}/".format(course["id"]), {"title": "x"}, format="json").status_code,
            403,
        )
        enrolled = self.student_client.post("/api/courses/{}/enroll/".format(course["id"]))
        self.assertEqual(enrolled.status_code, 201)
        self.assertEqual(self.student_client.post("/api/courses/{}/enroll/".format(course["id"])).status_code, 200)
        attempt = self.student_client.patch(
            "/api/enrollments/{}/".format(enrolled.data["id"]), {"status": "completed"}, format="json"
        )
        self.assertEqual(attempt.status_code, 403)
        marked = self.lead_client.patch(
            "/api/courses/{}/learners/{}/status/".format(course["id"], self.student.id), {"status": "completed"},
            format="json",
        )
        self.assertEqual(marked.status_code, 200, marked.data)
        self.assertEqual(Enrollment.objects.get(user=self.student).status, "completed")
        self.assertEqual(
            self.lead_client.patch(
                "/api/courses/{}/learners/{}/status/".format(course["id"], self.outsider.id), {"status": "completed"},
                format="json",
            ).status_code,
            404,
        )

    def test_course_validation_and_banner_upload(self):
        bad = self.lead_client.post(
            "/api/courses/",
            {"title": "Dates", "description": "x", "starts_on": "2026-12-10", "ends_on": "2026-12-01"},
            format="json",
        )
        self.assertEqual(bad.status_code, 400)
        bad_branch = self.lead_client.post(
            "/api/courses/", {"title": "Branch", "description": "x", "eligible_branches": ["MECH"]}, format="json"
        )
        self.assertEqual(bad_branch.status_code, 400)
        course = self.create_course(eligible_years=[3, 3])
        self.assertEqual(course["eligible_years"], [3])

        rejected = self.lead_client.post(
            "/api/courses/{}/banner/".format(course["id"]),
            {"banner": SimpleUploadedFile("banner.png", b"not really a png", content_type="image/png")},
            format="multipart",
        )
        self.assertEqual(rejected.status_code, 400)
        uploaded = self.lead_client.post(
            "/api/courses/{}/banner/".format(course["id"]), {"banner": png_upload("banner.png")}, format="multipart"
        )
        self.assertEqual(uploaded.status_code, 200, uploaded.data)
        self.assertTrue(uploaded.data["banner_download"])
        image = self.student_client.get(uploaded.data["banner_download"])
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image["Content-Type"], "image/png")
        self.assertEqual(self.outsider_client.get(uploaded.data["banner_download"]).status_code, 403)


class CourseCurriculumScheduleTests(CourseModuleTestCase):
    def test_curriculum_materials_and_module_completion(self):
        course = self.create_course()
        first = self.lead_client.post(
            "/api/courses/{}/modules/".format(course["id"]),
            {"title": "Foundations", "summary": "Data and models", "topics": ["Pandas", " ", "NumPy"]},
            format="json",
        )
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["topics"], ["Pandas", "NumPy"])
        second = self.lead_client.post(
            "/api/courses/{}/modules/".format(course["id"]), {"title": "Model evaluation"}, format="json"
        )
        reordered = self.lead_client.post(
            "/api/courses/{}/modules/reorder/".format(course["id"]), {"order": [second.data["id"], first.data["id"]]},
            format="json",
        )
        self.assertEqual([item["id"] for item in reordered.data], [second.data["id"], first.data["id"]])
        self.assertEqual(
            self.lead_client.post(
                "/api/courses/{}/modules/reorder/".format(course["id"]), {"order": [first.data["id"]]}, format="json"
            ).status_code,
            400,
        )

        material = self.lead_client.post(
            "/api/courses/{}/materials/".format(course["id"]),
            {"title": "Week 1 notes", "module": first.data["id"], "file": pdf_upload()},
            format="multipart",
        )
        self.assertEqual(material.status_code, 201, material.data)
        link = self.lead_client.post(
            "/api/courses/{}/materials/".format(course["id"]),
            {"title": "Reference", "url": "https://scikit-learn.org/stable/"}, format="json",
        )
        self.assertEqual(link.status_code, 201, link.data)
        fake = self.lead_client.post(
            "/api/courses/{}/materials/".format(course["id"]),
            {"file": SimpleUploadedFile("fake.pdf", b"MZ executable", content_type="application/pdf")},
            format="multipart",
        )
        self.assertEqual(fake.status_code, 400)
        self.assertEqual(
            self.student_client.post(
                "/api/courses/{}/materials/".format(course["id"]), {"title": "x", "url": "https://example.com"},
                format="json",
            ).status_code,
            403,
        )

        materials = self.student_client.get("/api/courses/{}/materials/".format(course["id"]))
        self.assertEqual(len(materials.data), 2)
        download = self.student_client.get(material.data["download_url"])
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b"".join(download.streaming_content)[:5], b"%PDF-")
        self.assertEqual(self.outsider_client.get(material.data["download_url"]).status_code, 403)
        self.assertTrue(Enrollment.objects.filter(user=self.student, course_id=course["id"]).exists())

        # Modules can no longer be self-marked: with no activities assigned the request is refused.
        done = self.student_client.post("/api/course-modules/{}/completion/".format(first.data["id"]))
        self.assertEqual(done.status_code, 400)
        self.assertEqual(done.data["status"], "no_activities")
        modules = self.student_client.get("/api/courses/{}/modules/".format(course["id"]))
        self.assertEqual({item["id"]: item["completed"] for item in modules.data}[first.data["id"]], False)
        progress = self.student_client.get("/api/courses/{}/progress/".format(course["id"]))
        self.assertEqual((progress.data["modules_completed"], progress.data["modules_total"]), (0, 2))
        self.assertEqual(progress.data["completion_percent"], 0)
        self.assertEqual(
            self.student_client.delete("/api/course-modules/{}/completion/".format(first.data["id"])).status_code, 400
        )

    def test_timetable_is_hidden_until_published(self):
        course = self.create_course()
        invalid = self.lead_client.post(
            "/api/courses/{}/timetable/".format(course["id"]),
            {"day_of_week": 0, "starts_at": "11:00", "ends_at": "10:00"}, format="json",
        )
        self.assertEqual(invalid.status_code, 400)
        slot = self.lead_client.post(
            "/api/courses/{}/timetable/".format(course["id"]),
            {"day_of_week": 2, "starts_at": "14:00", "ends_at": "15:30", "title": "Lab", "mode": "offline",
             "location": "AI Lab 2"},
            format="json",
        )
        self.assertEqual(slot.status_code, 201, slot.data)
        hidden = self.student_client.get("/api/courses/{}/timetable/".format(course["id"]))
        self.assertEqual((hidden.data["published"], hidden.data["slots"]), (False, []))
        self.lead_client.patch("/api/courses/{}/".format(course["id"]), {"timetable_published": True}, format="json")
        shown = self.student_client.get("/api/courses/{}/timetable/".format(course["id"]))
        self.assertEqual(shown.data["slots"][0]["location"], "AI Lab 2")


class CourseChatTests(CourseModuleTestCase):
    def test_doubts_replies_reactions_and_moderation(self):
        course = self.create_course()
        chat_url = "/api/courses/{}/chat/".format(course["id"])
        posted = self.student_client.post(chat_url, {"body": "How do we pick k in k-fold?", "is_doubt": True}, format="json")
        self.assertEqual(posted.status_code, 201, posted.data)
        doubt = posted.data["messages"][-1]
        self.assertTrue(doubt["is_doubt"])
        self.assertTrue(doubt["can_resolve"])

        reply = self.peer_client.post(chat_url, {"body": "Usually 5 or 10.", "parent": doubt["id"], "is_doubt": True}, format="json")
        reply_row = reply.data["messages"][-1]
        self.assertEqual(reply_row["parent"], doubt["id"])
        self.assertFalse(reply_row["is_doubt"])
        nested = self.student_client.post(chat_url, {"body": "Thanks!", "parent": reply_row["id"]}, format="json")
        self.assertEqual(nested.data["messages"][-1]["parent"], doubt["id"])

        reacted = self.peer_client.post("/api/course-chat/{}/reactions/".format(doubt["id"]), {"emoji": "👍"}, format="json")
        row = next(item for item in reacted.data["messages"] if item["id"] == doubt["id"])
        self.assertEqual(row["reactions"], [{"emoji": "👍", "count": 1, "reacted": True}])
        self.assertEqual(
            self.peer_client.post("/api/course-chat/{}/reactions/".format(doubt["id"]), {"emoji": "🤖"}, format="json").status_code,
            400,
        )
        toggled = self.peer_client.post("/api/course-chat/{}/reactions/".format(doubt["id"]), {"emoji": "👍"}, format="json")
        self.assertEqual(next(item for item in toggled.data["messages"] if item["id"] == doubt["id"])["reactions"], [])

        self.assertEqual(self.peer_client.delete("/api/course-chat/{}/".format(doubt["id"])).status_code, 403)
        self.assertEqual(
            self.peer_client.patch("/api/course-chat/{}/".format(doubt["id"]), {"is_pinned": True}, format="json").status_code,
            403,
        )
        pinned = self.lead_client.patch(
            "/api/course-chat/{}/".format(doubt["id"]), {"is_pinned": True, "is_resolved": True}, format="json"
        )
        row = next(item for item in pinned.data["messages"] if item["id"] == doubt["id"])
        self.assertTrue(row["is_pinned"] and row["is_resolved"])

        self.lead_client.patch("/api/courses/{}/".format(course["id"]), {"chat_locked": True}, format="json")
        blocked = self.student_client.post(chat_url, {"body": "Hello?"}, format="json")
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(self.lead_client.post(chat_url, {"body": "Chat reopens tomorrow."}, format="json").status_code, 201)

        deleted = self.student_client.delete("/api/course-chat/{}/".format(doubt["id"]))
        row = next(item for item in deleted.data["messages"] if item["id"] == doubt["id"])
        self.assertTrue(row["is_deleted"])
        self.assertEqual(row["body"], "")
        self.assertEqual(self.outsider_client.get(chat_url).status_code, 403)


class CourseOnlineTestTests(CourseModuleTestCase):
    def create_test(self, course, **overrides):
        now = timezone.now()
        payload = {
            "title": "Week 1 quiz",
            "test_type": "weekly",
            "topic": "Regression",
            "opens_at": (now - timedelta(minutes=5)).isoformat(),
            "closes_at": (now + timedelta(hours=1)).isoformat(),
            "duration_minutes": 20,
            "is_published": True,
            "questions": [
                {"prompt": "Which metric suits regression?", "options": ["Accuracy", "RMSE", "F1"], "answer": 1, "marks": 2},
                {"prompt": "Linear regression is supervised.", "options": ["True", "False"], "answer": 0, "marks": 1},
            ],
        }
        payload.update(overrides)
        response = self.lead_client.post("/api/courses/{}/tests/".format(course["id"]), payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_attempt_scoring_answer_secrecy_and_review(self):
        course = self.create_course()
        test = self.create_test(course)
        self.assertEqual(test["total_marks"], 3)
        question_ids = [question["id"] for question in test["questions"]]

        listing = self.student_client.get("/api/courses/{}/tests/".format(course["id"]))
        self.assertNotIn("questions", listing.data[0])
        self.assertEqual(listing.data[0]["state"], "open")

        started = self.student_client.post("/api/course-tests/{}/start/".format(test["id"]))
        self.assertEqual(started.status_code, 201, started.data)
        self.assertTrue(all("answer" not in question for question in started.data["questions"]))
        self.assertEqual(started.data["attempt"]["status"], "in_progress")

        bad = self.student_client.patch(
            "/api/course-tests/{}/attempt/".format(test["id"]), {"answers": {question_ids[0]: 9}}, format="json"
        )
        self.assertEqual(bad.status_code, 400)
        saved = self.student_client.patch(
            "/api/course-tests/{}/attempt/".format(test["id"]), {"answers": {question_ids[0]: 1}}, format="json"
        )
        self.assertEqual(saved.status_code, 200, saved.data)

        locked = self.lead_client.patch(
            "/api/course-tests/{}/".format(test["id"]),
            {"questions": [{"prompt": "Changed", "options": ["a", "b"], "answer": 0}]}, format="json",
        )
        self.assertEqual(locked.status_code, 400)

        submitted = self.student_client.post(
            "/api/course-tests/{}/submit/".format(test["id"]),
            {"answers": {question_ids[0]: 1, question_ids[1]: 1}}, format="json",
        )
        self.assertEqual(submitted.status_code, 200, submitted.data)
        self.assertEqual((submitted.data["attempt"]["score"], submitted.data["attempt"]["max_score"]), (2, 3))
        self.assertNotIn("review", submitted.data)
        self.assertEqual(
            self.student_client.post("/api/course-tests/{}/submit/".format(test["id"]), {}, format="json").status_code, 400
        )

        closed_at = timezone.now() - timedelta(minutes=1)
        CourseTest.objects.filter(pk=test["id"]).update(
            opens_at=closed_at - timedelta(hours=2), closes_at=closed_at
        )
        CourseTestAttempt.objects.filter(test_id=test["id"]).update(
            started_at=closed_at - timedelta(minutes=30),
            submitted_at=closed_at - timedelta(minutes=20),
        )
        review = self.student_client.get("/api/course-tests/{}/".format(test["id"]))
        self.assertEqual(review.data["review"][0]["answer"], 1)
        self.assertEqual(review.data["review"][1]["selected"], 1)

        results = self.lead_client.get("/api/course-tests/{}/results/".format(test["id"]))
        self.assertEqual(results.data["summary"]["submitted"], 1)
        self.assertEqual(results.data["summary"]["average_percent"], 67)
        self.assertEqual(results.data["questions"][1]["correct"], 0)

    def test_expired_attempts_are_submitted_with_saved_answers(self):
        course = self.create_course()
        test = self.create_test(course, duration_minutes=10)
        question_id = test["questions"][0]["id"]
        self.peer_client.post("/api/course-tests/{}/start/".format(test["id"]))
        self.peer_client.patch(
            "/api/course-tests/{}/attempt/".format(test["id"]), {"answers": {question_id: 1}}, format="json"
        )
        CourseTestAttempt.objects.filter(test_id=test["id"]).update(started_at=timezone.now() - timedelta(minutes=15))
        late = self.peer_client.post(
            "/api/course-tests/{}/submit/".format(test["id"]),
            {"answers": {question_id: 0, test["questions"][1]["id"]: 0}}, format="json",
        )
        self.assertEqual(late.status_code, 200, late.data)
        self.assertEqual(late.data["attempt"]["score"], 2)

    def test_unopened_and_unpublished_tests_cannot_be_started(self):
        course = self.create_course()
        now = timezone.now()
        future = self.create_test(
            course, opens_at=(now + timedelta(days=1)).isoformat(), closes_at=(now + timedelta(days=2)).isoformat()
        )
        self.assertEqual(self.student_client.post("/api/course-tests/{}/start/".format(future["id"])).status_code, 400)
        draft = self.create_test(course, is_published=False)
        self.assertEqual(self.student_client.post("/api/course-tests/{}/start/".format(draft["id"])).status_code, 404)
        empty = self.lead_client.post(
            "/api/courses/{}/tests/".format(course["id"]),
            {"title": "Empty", "opens_at": now.isoformat(), "closes_at": (now + timedelta(hours=1)).isoformat(),
             "is_published": True, "questions": []},
            format="json",
        )
        self.assertEqual(empty.status_code, 400)


class CourseTaskTests(CourseModuleTestCase):
    def create_task(self, course, **overrides):
        payload = {
            "title": "Week 1: Train a baseline",
            "instructions": "Share a screenshot of your notebook output.",
            "week_number": 1,
            "due_at": (timezone.now() + timedelta(days=3)).isoformat(),
            "max_score": 10,
            "accepts_images": True,
            "accepts_videos": False,
            "accepts_links": True,
            "max_files": 2,
            "is_published": True,
        }
        payload.update(overrides)
        response = self.lead_client.post("/api/courses/{}/tasks/".format(course["id"]), payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_submission_review_and_file_privacy(self):
        course = self.create_course()
        task = self.create_task(course)
        submit_url = "/api/course-tasks/{}/submission/".format(task["id"])

        self.assertEqual(self.student_client.post(submit_url, {"notes": "nothing"}, format="multipart").status_code, 400)
        video = self.student_client.post(
            submit_url, {"files": SimpleUploadedFile("demo.mp4", b"\x00\x00\x00\x18ftypmp42", content_type="video/mp4")},
            format="multipart",
        )
        self.assertEqual(video.status_code, 400)
        too_many = self.student_client.post(
            submit_url, {"files": [png_upload("a.png"), png_upload("b.png"), png_upload("c.png")]}, format="multipart"
        )
        self.assertEqual(too_many.status_code, 400)

        submitted = self.student_client.post(
            submit_url,
            {"files": [png_upload("output.png")], "link": "https://github.com/example/ml", "notes": "Baseline RMSE 3.2"},
            format="multipart",
        )
        self.assertEqual(submitted.status_code, 201, submitted.data)
        self.assertEqual(submitted.data["status"], "submitted")
        file_row = submitted.data["files"][0]
        self.assertEqual(file_row["kind"], "image")

        preview = self.student_client.get(file_row["preview_url"])
        self.assertEqual(preview.status_code, 200)
        self.assertNotIn("attachment", preview.get("Content-Disposition", ""))
        self.assertEqual(self.peer_client.get(file_row["download_url"]).status_code, 404)
        self.assertEqual(self.lead_client.get(file_row["download_url"]).status_code, 200)

        submissions = self.lead_client.get("/api/course-tasks/{}/submissions/".format(task["id"]))
        self.assertEqual(len(submissions.data["submissions"]), 1)
        self.assertEqual([row["id"] for row in submissions.data["missing"]], [self.peer.id])

        review_url = "/api/course-task-submissions/{}/review/".format(submitted.data["id"])
        self.assertEqual(self.student_client.patch(review_url, {"status": "approved", "score": 9}, format="json").status_code, 403)
        self.assertEqual(self.lead_client.patch(review_url, {"status": "approved", "score": 11}, format="json").status_code, 400)
        self.assertEqual(self.lead_client.patch(review_url, {"status": "approved"}, format="json").status_code, 400)
        approved = self.lead_client.patch(review_url, {"status": "approved", "score": 9, "feedback": "Clean work"}, format="json")
        self.assertEqual(approved.status_code, 200, approved.data)

        locked = self.student_client.post(submit_url, {"link": "https://github.com/example/v2"}, format="multipart")
        self.assertEqual(locked.status_code, 400)
        mine = self.student_client.get("/api/courses/{}/tasks/".format(course["id"]))
        self.assertEqual(mine.data[0]["state"], "approved")
        self.assertEqual(mine.data[0]["submission"]["feedback"], "Clean work")
        progress = self.student_client.get("/api/courses/{}/progress/".format(course["id"]))
        self.assertEqual(progress.data["task_percent"], 90)

    def test_deadlines_late_submissions_and_requested_changes(self):
        course = self.create_course()
        past = (timezone.now() - timedelta(hours=1)).isoformat()
        closed = self.create_task(course, due_at=past)
        self.assertEqual(
            self.student_client.post(
                "/api/course-tasks/{}/submission/".format(closed["id"]), {"link": "https://example.com/work"},
                format="multipart",
            ).status_code,
            400,
        )
        late_ok = self.create_task(course, title="Late allowed", due_at=past, allow_late=True)
        late = self.student_client.post(
            "/api/course-tasks/{}/submission/".format(late_ok["id"]), {"link": "https://example.com/late"},
            format="multipart",
        )
        self.assertEqual(late.status_code, 201, late.data)
        self.assertTrue(late.data["is_late"])

        open_task = self.create_task(course, title="Revise", due_at=(timezone.now() + timedelta(minutes=5)).isoformat())
        first = self.peer_client.post(
            "/api/course-tasks/{}/submission/".format(open_task["id"]), {"files": [png_upload()]}, format="multipart"
        )
        self.lead_client.patch(
            "/api/course-task-submissions/{}/review/".format(first.data["id"]),
            {"status": "needs_changes", "feedback": "Add the confusion matrix"}, format="json",
        )
        CourseTask.objects.filter(pk=open_task["id"]).update(due_at=timezone.now() - timedelta(minutes=1))
        resubmitted = self.peer_client.post(
            "/api/course-tasks/{}/submission/".format(open_task["id"]),
            {"files": [png_upload("matrix.png")], "remove_file_ids": [first.data["files"][0]["id"]]},
            format="multipart",
        )
        self.assertEqual(resubmitted.status_code, 201, resubmitted.data)
        self.assertEqual(resubmitted.data["status"], "submitted")
        self.assertEqual([item["name"] for item in resubmitted.data["files"]], ["matrix.png"])


class CourseFeedbackCertificateTests(CourseModuleTestCase):
    def test_feedback_summary_respects_anonymity(self):
        course = self.create_course()
        url = "/api/courses/{}/feedback/".format(course["id"])
        self.assertIsNone(self.student_client.get(url).data["feedback"])
        self.assertEqual(self.student_client.post(url, {"rating": 6, "instructor_rating": 5}, format="json").status_code, 400)
        saved = self.student_client.post(
            url, {"rating": 5, "instructor_rating": 4, "pace": "just_right", "highlights": "Great labs"}, format="json"
        )
        self.assertEqual(saved.status_code, 201, saved.data)
        updated = self.student_client.post(url, {"rating": 4, "instructor_rating": 4, "is_anonymous": True}, format="json")
        self.assertEqual(updated.data["feedback"]["id"], saved.data["feedback"]["id"])
        self.peer_client.post(url, {"rating": 2, "instructor_rating": 3, "pace": "too_fast", "would_recommend": False}, format="json")

        summary = self.lead_client.get(url)
        self.assertEqual(summary.data["summary"]["responses"], 2)
        self.assertEqual(summary.data["summary"]["average_rating"], 3.0)
        self.assertEqual(summary.data["summary"]["recommend_percent"], 50)
        self.assertEqual(summary.data["summary"]["pace"]["too_fast"], 1)
        names = [entry["student"]["full_name"] if entry["student"] else None for entry in summary.data["entries"]]
        self.assertIn(None, names)
        self.assertIn(self.peer.full_name, names)
        self.assertEqual(self.lead_client.post(url, {"rating": 5, "instructor_rating": 5}, format="json").status_code, 403)

    def test_certificates_are_generated_published_and_downloadable(self):
        course = self.create_course(starts_on="2026-11-01", ends_on="2026-12-01")
        url = "/api/courses/{}/certificates/".format(course["id"])
        self.assertEqual(self.student_client.post(url, {"user_ids": [self.student.id]}, format="json").status_code, 403)
        rejected = self.lead_client.post(url, {"user_ids": [self.outsider.id]}, format="json")
        self.assertEqual(rejected.status_code, 400)

        generated = self.lead_client.post(url, {"user_ids": [self.student.id, self.peer.id]}, format="json")
        self.assertEqual(generated.status_code, 201, generated.data)
        self.assertEqual(len(generated.data["created"]), 2)
        self.assertTrue(all(row["status"] == "draft" for row in generated.data["created"]))
        self.assertEqual(
            Enrollment.objects.filter(course_id=course["id"], status=Enrollment.Status.COMPLETED).count(), 2
        )
        again = self.lead_client.post(url, {"user_ids": [self.student.id]}, format="json")
        self.assertEqual((again.data["created"], again.data["skipped"]), ([], [self.student.full_name]))

        self.assertEqual(self.student_client.get(url).data, [])
        mine = next(row for row in generated.data["created"] if row["recipient"] == self.student.id)
        self.assertEqual(self.student_client.get(mine["download_url"]).status_code, 404)
        published = self.lead_client.patch(
            "/api/course-certificates/{}/".format(mine["id"]), {"status": "published"}, format="json"
        )
        self.assertEqual(published.status_code, 200, published.data)

        visible = self.student_client.get(url)
        self.assertEqual([row["id"] for row in visible.data], [mine["id"]])
        general = self.student_client.get("/api/certificates/")
        self.assertIn(mine["certificate_id"], [row["certificate_id"] for row in general.data])
        pdf = self.student_client.get(mine["download_url"])
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertEqual(self.peer_client.get(mine["download_url"]).status_code, 404)

        certificate = Certificate.objects.get(pk=mine["id"])
        self.assertEqual(certificate.course_id, course["id"])
        self.assertEqual(certificate.event_name, "Applied Machine Learning")
        self.assertEqual(certificate.department, "CSE (AI&ML)")
        verified = APIClient().get("/api/certificates/verify/{}/".format(certificate.certificate_id))
        self.assertTrue(verified.data["verified"])

        draft = next(row for row in generated.data["created"] if row["recipient"] == self.peer.id)
        self.assertEqual(self.lead_client.delete("/api/course-certificates/{}/".format(draft["id"])).status_code, 204)
        self.assertEqual(self.lead_client.delete("/api/course-certificates/{}/".format(mine["id"])).status_code, 400)
        revoked = self.lead_client.patch(
            "/api/course-certificates/{}/".format(mine["id"]), {"status": "revoked", "revoked_reason": "Issued in error"},
            format="json",
        )
        self.assertEqual(revoked.data["status"], "revoked")
        self.assertEqual(self.student_client.get(url).data, [])

        Course.objects.filter(pk=course["id"]).delete()
        certificate.refresh_from_db()
        self.assertIsNone(certificate.course_id)

    def test_lead_progress_lists_every_assigned_learner(self):
        course = self.create_course()
        self.student_client.post("/api/courses/{}/enroll/".format(course["id"]))
        progress = self.lead_client.get("/api/courses/{}/progress/".format(course["id"]))
        self.assertEqual(progress.status_code, 200)
        self.assertEqual(progress.data["summary"]["learners"], 2)
        self.assertEqual(progress.data["summary"]["started"], 1)
        statuses = {row["student"]["id"]: row["status"] for row in progress.data["learners"]}
        self.assertEqual(statuses, {self.student.id: "ongoing", self.peer.id: "not_started"})
