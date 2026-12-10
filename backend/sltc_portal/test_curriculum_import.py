"""Tests for auto-filling a course from an uploaded curriculum PDF."""

from datetime import date, time, timedelta

import pymupdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from django.utils import timezone

from .course_models import CourseModule, CourseTask
from .curriculum_import import CurriculumReadError, extract_curriculum
from .models import Course
from .test_courses import CourseModuleTestCase

HEADER = "SLTC  |  Data Science Bootcamp Program  |  Curriculum"


def build_pdf(pages, header=None):
    """Make a text PDF. Each page is a list of (text, font size, bold) lines."""
    document = pymupdf.open()
    for number, lines in enumerate(pages, start=1):
        page = document.new_page(width=595, height=842)
        if header:
            page.insert_text((40, 24), header, fontsize=8, fontname="helv")
            page.insert_text((40, 36), "Page {}".format(number), fontsize=8, fontname="helv")
        y = 50
        for text, size, bold in lines:
            y += size * 1.7
            page.insert_text((40, y), text, fontsize=size, fontname="hebo" if bold else "helv")
    data = document.tobytes()
    document.close()
    return data


def sltc_style_pdf():
    return build_pdf([
        [
            ("SLTC", 9, True),
            ("Data Science Bootcamp Program", 22, True),
            ("A 2-week hands-on curriculum: from Python basics to a first model.", 12, False),
            ("1. Program Overview", 15, True),
            ("Duration", 10, True), ("2 Weeks", 10, False),
            ("For", 10, True), ("Second year students (no ML background needed)", 10, False),
            ("Core Stack", 10, True), ("Python + pandas + scikit-learn", 10, False),
            ("2. What Students Will Learn", 15, True),
            ("- Clean and explore data with pandas.", 10, False),
            ("- Train and evaluate a first model.", 10, False),
            ("3. Week-by-Week Plan", 15, True),
        ],
        [
            ("Week 1", 10, True), ("Python Foundations", 10, True),
            ("Session 1", 10, True), ("Python Basics: Variables, loops and functions", 10, False),
            ("Session 2", 10, True), ("Pandas Intro: DataFrames and", 10, False), ("cleaning messy columns", 10, False),
            ("Weekly Task", 10, True), ("Clean the hostel survey dataset and share a notebook.", 10, False),
            ("Month 2", 10, True), ("Modelling Month", 10, False), ("Weeks 2-2 | Sessions 3-4", 10, False),
            ("Week 2", 10, True), ("Modelling", 10, True),
            ("Session 3", 10, True), ("Regression: Fit a line to mess demand", 10, False),
            ("Weekly Task", 10, True), ("Final Submission: Predict hostel mess demand.", 10, False),
            ("4. Final Project", 15, True),
            ("- Campus Event Portal", 10, False),
        ],
    ], header=HEADER)


def module_style_pdf():
    return build_pdf([[
        ("Intro to Cloud Computing", 20, True),
        ("Learn cloud fundamentals in three modules.", 11, False),
        ("Module 1: Cloud Basics", 13, True),
        ("- What is cloud computing", 11, False),
        ("- IaaS, PaaS and SaaS", 11, False),
        ("Assignment: Compare three cloud providers in a table.", 11, False),
        ("Module 2 - Compute", 13, True),
        ("- Virtual machines", 11, False),
        ("Module 3: Storage", 13, True),
        ("Store files in object storage and serve a static site.", 11, False),
    ]])


def scanned_pdf():
    document = pymupdf.open()
    page = document.new_page()
    page.draw_rect(pymupdf.Rect(40, 40, 300, 300), color=(0, 0, 0), fill=(0.9, 0.9, 0.9))
    data = document.tobytes()
    document.close()
    return data


def upload(data, name="curriculum.pdf"):
    return SimpleUploadedFile(name, data, content_type="application/pdf")


class CurriculumReaderTests(SimpleTestCase):
    def test_reads_sltc_week_by_week_curriculum(self):
        result = extract_curriculum(sltc_style_pdf(), "Data_Science.pdf")
        course = result["course"]

        self.assertEqual(course["title"], "Data Science Bootcamp Program")
        self.assertEqual(course["short_description"], "A 2-week hands-on curriculum: from Python basics to a first model.")
        self.assertEqual(course["duration_weeks"], 2)
        self.assertIn("Duration: 2 Weeks", course["description"])
        self.assertIn("Who it is for: Second year students (no ML background needed)", course["description"])
        self.assertIn("• Train and evaluate a first model.", course["description"])
        self.assertEqual(result["outcomes"], ["Clean and explore data with pandas.", "Train and evaluate a first model."])
        self.assertEqual(result["pages"], 2)
        self.assertEqual(result["unit_label"], "Week")
        self.assertEqual(result["warnings"], [])

        first, second = result["modules"]
        self.assertEqual((first["number"], first["title"]), (1, "Python Foundations"))
        self.assertEqual(first["topics"], ["Python Basics", "Pandas Intro"])
        # A wrapped session line is joined back together.
        self.assertIn("Pandas Intro — DataFrames and cleaning messy columns", first["summary"])
        self.assertEqual((second["number"], second["title"], second["topics"]), (2, "Modelling", ["Regression"]))
        # Group headings between weeks and sections after the plan are not topics.
        everything = str(result["modules"]) + str(result["tasks"])
        for stray in ("Month 2", "Modelling Month", "Weeks 2-2", "Campus Event Portal", "Page 2", HEADER):
            self.assertNotIn(stray, everything)

        self.assertEqual(result["tasks"], [
            {"number": 1, "week_number": 1, "title": "Week 1 task: Python Foundations",
             "instructions": "Clean the hostel survey dataset and share a notebook."},
            {"number": 2, "week_number": 2, "title": "Final Submission",
             "instructions": "Final Submission: Predict hostel mess demand."},
        ])

    def test_reads_module_layout_with_bullets_and_inline_assignment(self):
        result = extract_curriculum(module_style_pdf())

        self.assertEqual(result["course"]["title"], "Intro to Cloud Computing")
        self.assertEqual(result["course"]["short_description"], "Learn cloud fundamentals in three modules.")
        self.assertIsNone(result["course"]["duration_weeks"])
        self.assertEqual(result["unit_label"], "Module")
        self.assertEqual([module["title"] for module in result["modules"]], ["Cloud Basics", "Compute", "Storage"])
        self.assertEqual(result["modules"][0]["topics"], ["What is cloud computing", "IaaS, PaaS and SaaS"])
        self.assertEqual(result["modules"][2]["topics"], [])
        self.assertEqual(result["modules"][2]["summary"], "Store files in object storage and serve a static site.")
        self.assertEqual(result["tasks"], [{
            "number": 1, "week_number": None, "title": "Module 1 task: Cloud Basics",
            "instructions": "Compare three cloud providers in a table.",
        }])

    def test_document_without_a_plan_still_fills_course_details(self):
        data = build_pdf([[
            ("Public Speaking Circle", 20, True),
            ("Weekly practice to speak with confidence.", 11, False),
            ("Members meet every Friday to present and give feedback.", 11, False),
        ]])
        result = extract_curriculum(data)

        self.assertEqual(result["course"]["title"], "Public Speaking Circle")
        self.assertEqual(result["modules"], [])
        self.assertEqual(result["tasks"], [])
        self.assertTrue(any("No week-by-week" in warning for warning in result["warnings"]))

    def test_scanned_password_protected_and_damaged_files_are_explained(self):
        with self.assertRaisesMessage(CurriculumReadError, "looks scanned"):
            extract_curriculum(scanned_pdf())

        document = pymupdf.open()
        document.new_page().insert_text((40, 60), "Secret syllabus", fontsize=12)
        locked = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner-pass", user_pw="user-pass")
        document.close()
        with self.assertRaisesMessage(CurriculumReadError, "password-protected"):
            extract_curriculum(locked)

        with self.assertRaisesMessage(CurriculumReadError, "could not be opened"):
            extract_curriculum(b"%PDF-1.7\nthis is not really a pdf")


class CurriculumImportApiTests(CourseModuleTestCase):
    def test_lead_reads_pdf_without_anything_being_saved(self):
        response = self.lead_client.post("/api/courses/curriculum/extract/", {"file": upload(sltc_style_pdf())}, format="multipart")

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["course"]["title"], "Data Science Bootcamp Program")
        self.assertEqual(len(response.data["modules"]), 2)
        self.assertEqual(response.data["file_name"], "curriculum.pdf")
        self.assertEqual((Course.objects.count(), CourseModule.objects.count(), CourseTask.objects.count()), (0, 0, 0))

    def test_extract_is_lead_only_and_rejects_unusable_files(self):
        response = self.student_client.post("/api/courses/curriculum/extract/", {"file": upload(sltc_style_pdf())}, format="multipart")
        self.assertEqual(response.status_code, 403)

        response = self.lead_client.post("/api/courses/curriculum/extract/", {}, format="multipart")
        self.assertEqual(response.status_code, 400)

        response = self.lead_client.post(
            "/api/courses/curriculum/extract/", {"file": upload(b"PK\x03\x04 not a pdf", "plan.docx")}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("not accepted", str(response.data))

        response = self.lead_client.post(
            "/api/courses/curriculum/extract/", {"file": upload(b"hello world", "fake.pdf")}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("does not look like a valid PDF", str(response.data))

        response = self.lead_client.post("/api/courses/curriculum/extract/", {"file": upload(scanned_pdf())}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertIn("looks scanned", str(response.data))

    def import_payload(self):
        suggestions = extract_curriculum(sltc_style_pdf())
        return {"modules": suggestions["modules"], "tasks": suggestions["tasks"]}

    def test_import_appends_modules_and_creates_draft_tasks_due_each_week(self):
        course = self.create_course(starts_on="2027-01-04")
        self.lead_client.post("/api/courses/{}/modules/".format(course["id"]), {"title": "Orientation"}, format="json")

        response = self.lead_client.post("/api/courses/{}/curriculum/import/".format(course["id"]), self.import_payload(), format="json")

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["modules_created"], 2)
        self.assertEqual(response.data["tasks_created"], 2)
        self.assertEqual(response.data["tasks_counted_from"], "2027-01-04")
        modules = list(CourseModule.objects.filter(course_id=course["id"]).order_by("position"))
        self.assertEqual([module.title for module in modules], ["Orientation", "Python Foundations", "Modelling"])
        self.assertEqual([module.position for module in modules], [1, 2, 3])
        self.assertEqual(modules[1].topics, ["Python Basics", "Pandas Intro"])

        tasks = list(CourseTask.objects.filter(course_id=course["id"]).order_by("week_number"))
        self.assertEqual([task.week_number for task in tasks], [1, 2])
        self.assertTrue(all(not task.is_published and task.created_by_id == self.lead.id for task in tasks))
        due = [timezone.localtime(task.due_at) for task in tasks]
        self.assertEqual([moment.date() for moment in due], [date(2027, 1, 10), date(2027, 1, 17)])
        self.assertTrue(all(moment.time() == time(23, 59) for moment in due))

        # Draft tasks stay hidden from students until the Lead publishes them.
        response = self.student_client.get("/api/courses/{}/tasks/".format(course["id"]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_tasks_count_from_today_when_course_has_no_start_date(self):
        course = self.create_course()
        payload = self.import_payload()
        response = self.lead_client.post(
            "/api/courses/{}/curriculum/import/".format(course["id"]), {"modules": [], "tasks": payload["tasks"][:1]}, format="json"
        )

        self.assertEqual(response.status_code, 201, response.data)
        task = CourseTask.objects.get(course_id=course["id"])
        self.assertEqual(timezone.localtime(task.due_at).date(), timezone.localdate() + timedelta(days=6))

    def test_import_is_all_or_nothing_and_lead_only(self):
        course = self.create_course()
        url = "/api/courses/{}/curriculum/import/".format(course["id"])
        payload = self.import_payload()
        payload["modules"].append({"title": "   ", "topics": []})

        response = self.lead_client.post(url, payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Module 3", str(response.data))
        self.assertEqual((CourseModule.objects.count(), CourseTask.objects.count()), (0, 0))

        self.assertEqual(self.lead_client.post(url, {"modules": [], "tasks": []}, format="json").status_code, 400)
        self.assertEqual(self.lead_client.post(url, {"modules": "Week 1"}, format="json").status_code, 400)
        self.assertEqual(self.lead_client.post(url, {"modules": [{"title": "x"}] * 61}, format="json").status_code, 400)
        self.assertEqual(self.student_client.post(url, self.import_payload(), format="json").status_code, 403)
        self.assertEqual(self.lead_client.post("/api/courses/999999/curriculum/import/", self.import_payload(), format="json").status_code, 404)
        self.assertEqual((CourseModule.objects.count(), CourseTask.objects.count()), (0, 0))
