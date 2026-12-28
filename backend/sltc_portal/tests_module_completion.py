"""Verified module completion and Lead submission tracking.

A module completes only when every published, required task and test linked to it is satisfied;
students cannot mark it themselves, and Leads see submissions only for courses they manage.
"""

from datetime import timedelta

from django.utils import timezone

from .course_models import CourseModuleCompletion, CourseTaskSubmission
from .models import Enrollment, User
from .test_courses import CourseModuleTestCase, png_upload


class ModuleCompletionTestCase(CourseModuleTestCase):
    def setUp(self):
        super().setUp()
        self.course = self.create_course()
        self.module = self.add_module("Module 1 · Foundations")
        self.other_module = self.add_module("Module 2 · Projects")

    def add_module(self, title, course=None):
        course = course or self.course
        response = self.lead_client.post("/api/courses/{}/modules/".format(course["id"]), {"title": title}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def add_task(self, module=None, client=None, **overrides):
        payload = {
            "title": "Build a page", "instructions": "Submit a screenshot or link.",
            "due_at": (timezone.now() + timedelta(days=3)).isoformat(), "is_published": True,
            "module": module["id"] if module else None,
        }
        payload.update(overrides)
        response = (client or self.lead_client).post(
            "/api/courses/{}/tasks/".format(self.course["id"]), payload, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def add_test(self, module=None, **overrides):
        now = timezone.now()
        payload = {
            "title": "Module quiz", "test_type": "topic",
            "opens_at": (now - timedelta(minutes=5)).isoformat(), "closes_at": (now + timedelta(hours=1)).isoformat(),
            "duration_minutes": 20, "is_published": True, "module": module["id"] if module else None,
            "questions": [{"prompt": "2 + 2?", "options": ["3", "4"], "answer": 1, "marks": 2}],
        }
        payload.update(overrides)
        response = self.lead_client.post("/api/courses/{}/tests/".format(self.course["id"]), payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def submit_task(self, task, client=None, data=None):
        response = (client or self.student_client).post(
            "/api/course-tasks/{}/submission/".format(task["id"]), data or {"link": "https://example.com/work"},
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def take_test(self, test, client=None, answer=1):
        client = client or self.student_client
        started = client.post("/api/course-tests/{}/start/".format(test["id"]))
        self.assertIn(started.status_code, (200, 201), started.data)
        question = started.data["questions"][0]["id"]
        submitted = client.post("/api/course-tests/{}/submit/".format(test["id"]), {"answers": {question: answer}}, format="json")
        self.assertEqual(submitted.status_code, 200, submitted.data)
        return submitted.data

    def progress_of(self, module=None, client=None):
        module = module or self.module
        modules = (client or self.student_client).get("/api/courses/{}/modules/".format(self.course["id"])).data
        return next(item for item in modules if item["id"] == module["id"])

    def completion_row(self, module=None, student=None):
        return CourseModuleCompletion.objects.filter(
            module_id=(module or self.module)["id"], student=student or self.student
        ).first()


class VerifiedCompletionTests(ModuleCompletionTestCase):
    def test_student_cannot_manually_complete_a_module_with_open_requirements(self):
        self.add_task(self.module)
        response = self.student_client.post("/api/course-modules/{}/completion/".format(self.module["id"]))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data["completed"])
        self.assertIn("Build a page", response.data["detail"])
        self.assertIsNone(self.completion_row())
        # A client-sent flag changes nothing either.
        forced = self.student_client.post(
            "/api/course-modules/{}/completion/".format(self.module["id"]), {"completed": True}, format="json"
        )
        self.assertEqual(forced.status_code, 400)
        self.assertFalse(self.progress_of()["completed"])
        self.assertEqual(
            self.student_client.delete("/api/course-modules/{}/completion/".format(self.module["id"])).status_code, 400
        )

    def test_module_with_no_activities_cannot_be_completed(self):
        self.add_task(None)  # a course-wide task does not belong to any module
        self.add_task(self.module, is_published=False)  # drafts are not assigned yet
        progress = self.progress_of()["progress"]
        self.assertEqual(progress["status"], "no_activities")
        self.assertEqual(progress["required_total"], 0)
        self.assertIn("No learning activities have been assigned to this module yet", progress["message"])
        response = self.student_client.post("/api/course-modules/{}/completion/".format(self.module["id"]))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["detail"], progress["message"])
        self.assertIsNone(self.completion_row())

    def test_incomplete_tasks_keep_the_module_in_progress(self):
        first = self.add_task(self.module, title="Wireframe")
        self.add_task(self.module, title="Final page")
        self.assertEqual(self.progress_of()["progress"]["status"], "not_started")
        self.submit_task(first)
        progress = self.progress_of()["progress"]
        self.assertEqual((progress["status"], progress["completed_count"], progress["pending_count"]), ("in_progress", 1, 1))
        self.assertEqual(progress["remaining"], ["Final page"])
        self.assertFalse(self.progress_of()["completed"])

    def test_empty_submission_counts_for_nothing(self):
        task = self.add_task(self.module)
        empty = self.student_client.post("/api/course-tasks/{}/submission/".format(task["id"]), {}, format="multipart")
        self.assertEqual(empty.status_code, 400)
        self.assertFalse(CourseTaskSubmission.objects.exists())
        self.assertEqual(self.progress_of()["progress"]["status"], "not_started")

    def test_incomplete_test_keeps_the_module_open(self):
        test = self.add_test(self.module)
        self.student_client.post("/api/course-tests/{}/start/".format(test["id"]))  # started, never submitted
        progress = self.progress_of()["progress"]
        self.assertEqual((progress["status"], progress["completed_count"]), ("in_progress", 0))
        self.assertIsNone(self.completion_row())

    def test_tasks_and_tests_must_both_be_satisfied(self):
        task = self.add_task(self.module)
        test = self.add_test(self.module)
        self.submit_task(task)
        self.assertEqual(self.progress_of()["progress"]["status"], "in_progress")
        self.take_test(test, answer=0)  # a wrong answer still completes the attempt: tests have no pass mark
        module = self.progress_of()
        self.assertTrue(module["completed"])
        self.assertEqual(module["progress"]["status"], "completed")
        self.assertIsNotNone(module["progress"]["completed_at"])
        self.assertIsNotNone(self.completion_row().verified_at)
        progress = self.student_client.get("/api/courses/{}/progress/".format(self.course["id"])).data
        self.assertEqual(progress["modules_completed"], 1)
        self.assertTrue(next(item for item in progress["modules"] if item["id"] == self.module["id"])["completed"])

    def test_revision_request_reopens_and_resubmission_completes(self):
        task = self.add_task(self.module)
        submission = self.submit_task(task)
        self.assertTrue(self.progress_of()["completed"])  # a valid submission counts while awaiting review
        review = self.lead_client.patch(
            "/api/course-task-submissions/{}/review/".format(submission["id"]),
            {"status": "needs_changes", "feedback": "Add the footer."}, format="json",
        )
        self.assertEqual(review.status_code, 200, review.data)
        self.assertEqual(self.progress_of()["progress"]["status"], "submission_pending")
        row = self.completion_row()
        self.assertIsNone(row.verified_at)  # kept, not deleted
        self.submit_task(task, data={"link": "https://example.com/fixed"})
        self.assertTrue(self.progress_of()["completed"])
        self.lead_client.patch(
            "/api/course-task-submissions/{}/review/".format(submission["id"]),
            {"status": "approved", "score": 9, "feedback": "Great"}, format="json",
        )
        activities = self.student_client.get("/api/course-modules/{}/activities/".format(self.module["id"])).data
        self.assertEqual(activities["progress"]["status"], "completed")
        self.assertEqual(activities["tasks"][0]["submission"]["score"], 9)
        self.assertEqual(activities["tasks"][0]["submission"]["feedback"], "Great")

    def test_optional_drafts_and_newly_published_requirements(self):
        self.add_task(self.module, title="Stretch goal", is_required=False)
        required = self.add_task(self.module, title="Core task")
        self.add_task(self.module, title="Next week", is_published=False)
        self.submit_task(required)
        self.assertTrue(self.progress_of()["completed"])
        self.assertEqual(self.progress_of()["progress"]["required_total"], 1)

        # Publishing another required task reopens the module; history is kept.
        draft = next(t for t in self.lead_client.get("/api/courses/{}/tasks/".format(self.course["id"])).data if t["title"] == "Next week")
        self.lead_client.patch("/api/course-tasks/{}/".format(draft["id"]), {"is_published": True}, format="json")
        self.assertEqual(self.progress_of()["progress"]["status"], "in_progress")
        self.assertIsNotNone(self.completion_row())
        self.assertIsNone(self.completion_row().verified_at)
        self.assertEqual(CourseTaskSubmission.objects.filter(student=self.student).count(), 1)

        # Withdrawing (unpublishing) it completes the module again.
        self.lead_client.patch("/api/course-tasks/{}/".format(draft["id"]), {"is_published": False}, format="json")
        self.assertTrue(self.progress_of()["completed"])

    def test_missed_deadline_blocks_completion(self):
        self.add_task(self.module, due_at=(timezone.now() - timedelta(hours=1)).isoformat())
        progress = self.progress_of()["progress"]
        self.assertEqual(progress["status"], "not_started")
        activities = self.student_client.get("/api/course-modules/{}/activities/".format(self.module["id"])).data
        self.assertEqual(activities["progress"]["items"][0]["status"], "missed")

    def test_legacy_self_marked_completions_are_kept_but_do_not_count(self):
        legacy = CourseModuleCompletion.objects.create(module_id=self.module["id"], student=self.student)
        self.add_task(self.module)
        self.assertFalse(self.progress_of()["completed"])
        progress = self.student_client.get("/api/courses/{}/progress/".format(self.course["id"])).data
        self.assertEqual(progress["modules_completed"], 0)
        self.assertTrue(CourseModuleCompletion.objects.filter(pk=legacy.pk).exists())

    def test_module_must_belong_to_the_course(self):
        other_course = self.create_course(title="Other course")
        foreign = self.add_module("Foreign", course=other_course)
        response = self.lead_client.post(
            "/api/courses/{}/tasks/".format(self.course["id"]),
            {"title": "x", "instructions": "y", "due_at": timezone.now().isoformat(), "module": foreign["id"]},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("module", response.data)

    def test_student_sees_only_the_selected_modules_activities(self):
        mine = self.add_task(self.module, title="Module one task")
        self.add_task(self.other_module, title="Module two task")
        self.add_task(None, title="Course-wide task")
        self.add_task(self.module, title="Hidden draft", is_published=False)
        test = self.add_test(self.module, title="Module one quiz")
        self.add_test(self.other_module, title="Module two quiz")
        data = self.student_client.get("/api/course-modules/{}/activities/".format(self.module["id"])).data
        self.assertEqual([task["title"] for task in data["tasks"]], ["Module one task"])
        self.assertEqual([item["title"] for item in data["tests"]], ["Module one quiz"])
        self.assertNotIn("questions", data["tests"][0])
        self.assertEqual(data["progress"]["required_total"], 2)
        self.assertEqual(data["tasks"][0]["id"], mine["id"])
        self.assertEqual(data["tests"][0]["id"], test["id"])
        # Students outside the course's branch and year cannot open it.
        self.assertEqual(self.outsider_client.get("/api/course-modules/{}/activities/".format(self.module["id"])).status_code, 403)


class SubmissionSecurityTests(ModuleCompletionTestCase):
    def setUp(self):
        super().setUp()
        self.other_lead, self.other_lead_client = self.make_user("otherlead", role=User.Role.LEAD)

    def test_students_cannot_submit_for_someone_else(self):
        task = self.add_task(self.module)
        self.student_client.post(
            "/api/course-tasks/{}/submission/".format(task["id"]),
            {"link": "https://example.com/mine", "student": self.peer.id, "student_id": self.peer.id},
            format="multipart",
        )
        self.assertEqual(list(CourseTaskSubmission.objects.values_list("student_id", flat=True)), [self.student.id])
        self.assertFalse(self.progress_of(client=self.peer_client)["completed"])
        self.assertTrue(self.progress_of()["completed"])
        # Students cannot use the Lead monitoring endpoints.
        tracking = "/api/courses/{}/submission-tracking/".format(self.course["id"])
        self.assertEqual(self.student_client.get(tracking).status_code, 403)
        record = "/api/courses/{}/learners/{}/record/".format(self.course["id"], self.peer.id)
        self.assertEqual(self.student_client.get(record).status_code, 403)

    def test_other_leads_cannot_see_or_review_this_courses_submissions(self):
        task = self.add_task(self.module)
        submission = self.submit_task(task, data={"files": [png_upload()]})
        test = self.add_test(self.module)
        urls = [
            "/api/courses/{}/submission-tracking/".format(self.course["id"]),
            "/api/courses/{}/learners/{}/record/".format(self.course["id"], self.student.id),
            "/api/course-tasks/{}/submissions/".format(task["id"]),
            "/api/course-tests/{}/results/".format(test["id"]),
            "/api/courses/{}/progress/".format(self.course["id"]),
            submission["files"][0]["download_url"],
        ]
        for url in urls:
            self.assertEqual(self.other_lead_client.get(url).status_code, 403, url)
            self.assertEqual(self.lead_client.get(url).status_code, 200, url)
        review = self.other_lead_client.patch(
            "/api/course-task-submissions/{}/review/".format(submission["id"]),
            {"status": "approved", "score": 5}, format="json",
        )
        self.assertEqual(review.status_code, 403)
        self.assertEqual(CourseTaskSubmission.objects.get(pk=submission["id"]).status, "submitted")

    def test_the_course_instructor_can_monitor(self):
        from .models import Course

        Course.objects.filter(pk=self.course["id"]).update(instructor=self.other_lead)
        self.assertEqual(
            self.other_lead_client.get("/api/courses/{}/submission-tracking/".format(self.course["id"])).status_code, 200
        )


class LeadTrackingTests(ModuleCompletionTestCase):
    def test_tracking_table_and_learner_record_are_accurate(self):
        task = self.add_task(self.module, title="Wireframe")
        test = self.add_test(self.module, title="Quiz")
        self.add_task(self.other_module, title="Later")
        submission = self.submit_task(task, data={"files": [png_upload()], "link": "https://example.com/w", "notes": "v1"})
        self.take_test(test, client=self.peer_client)
        self.take_test(test)

        data = self.lead_client.get("/api/courses/{}/submission-tracking/".format(self.course["id"])).data
        self.assertEqual(data["module"], self.module["id"])
        rows = {row["student"]["id"]: row for row in data["rows"]}
        self.assertEqual(set(rows), {self.student.id, self.peer.id})
        mine, peer = rows[self.student.id], rows[self.peer.id]
        self.assertEqual((mine["module_status"], mine["completed_count"], mine["pending_count"]), ("completed", 2, 0))
        self.assertEqual(mine["under_review"], 1)
        self.assertIsNotNone(mine["last_activity"])
        self.assertEqual((peer["module_status"], peer["completed_count"], peer["pending_count"]), ("in_progress", 1, 1))
        summary = next(item for item in data["modules"] if item["id"] == self.module["id"])
        self.assertEqual((summary["required_total"], summary["completed"], summary["in_progress"], summary["under_review"]), (2, 1, 1, 1))
        self.assertEqual(data["summary"]["modules_with_activities"], 2)

        second = self.lead_client.get(
            "/api/courses/{}/submission-tracking/?module={}".format(self.course["id"], self.other_module["id"])
        ).data
        self.assertEqual({row["module_status"] for row in second["rows"]}, {"not_started"})
        self.assertEqual(
            self.lead_client.get("/api/courses/{}/submission-tracking/?module=999999".format(self.course["id"])).status_code, 400
        )

        record = self.lead_client.get(
            "/api/courses/{}/learners/{}/record/".format(self.course["id"], self.student.id)
        ).data
        first = next(item for item in record["modules"] if item["id"] == self.module["id"])
        self.assertEqual(first["progress"]["status"], "completed")
        saved = first["tasks"][0]["submission"]
        self.assertEqual((saved["id"], saved["link"], saved["notes"], len(saved["files"])), (submission["id"], "https://example.com/w", "v1", 1))
        self.assertEqual(first["tests"][0]["attempt"]["status"], "submitted")
        self.assertEqual(first["tests"][0]["attempt"]["score"], 2)

        # Reviewing from the record updates the student's side.
        self.lead_client.patch(
            "/api/course-task-submissions/{}/review/".format(submission["id"]),
            {"status": "approved", "score": 8, "feedback": "Neat"}, format="json",
        )
        refreshed = self.lead_client.get("/api/courses/{}/submission-tracking/".format(self.course["id"])).data
        self.assertEqual(next(r for r in refreshed["rows"] if r["student"]["id"] == self.student.id)["under_review"], 0)
        mine_tasks = self.student_client.get("/api/courses/{}/tasks/".format(self.course["id"])).data
        self.assertEqual(next(t for t in mine_tasks if t["id"] == task["id"])["submission"]["score"], 8)

    def test_existing_workflows_and_enrollments_stay_intact(self):
        task = self.add_task(None, title="Course-wide")
        self.submit_task(task)
        listing = self.lead_client.get("/api/course-tasks/{}/submissions/".format(task["id"])).data
        self.assertEqual(len(listing["submissions"]), 1)
        self.assertTrue(Enrollment.objects.filter(user=self.student, course_id=self.course["id"]).exists())
        progress = self.student_client.get("/api/courses/{}/progress/".format(self.course["id"])).data
        self.assertEqual((progress["tasks_submitted"], progress["tasks_total"]), (1, 1))
