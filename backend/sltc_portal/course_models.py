"""Data model for the Courses module (curriculum, timetable, chat, tests, tasks, feedback).

These models are imported at the bottom of ``models.py`` so Django registers them
under the ``sltc_portal`` app.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from .fields import JSONTextField
from .models import Course


class CourseModule(models.Model):
    """One unit of a course curriculum, shown in order."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="modules")
    title = models.CharField(max_length=180)
    summary = models.TextField(blank=True)
    topics = JSONTextField(default=list, blank=True)
    position = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["position", "id"]


class CourseModuleCompletion(models.Model):
    """A student's completion of one module.

    ``verified_at`` is set by ``course_completion.sync_completions`` when every published, required
    task and test of the module is satisfied, and cleared again if that stops being true. Rows from the
    older self-marked "done" button have ``verified_at`` empty: they are kept as history but never count.
    """

    module = models.ForeignKey(CourseModule, on_delete=models.CASCADE, related_name="completions")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_module_completions"
    )
    completed_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["module", "student"], name="unique_course_module_completion")
        ]


class CourseMaterial(models.Model):
    class Kind(models.TextChoices):
        FILE = "file", "File"
        LINK = "link", "Link"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="materials")
    module = models.ForeignKey(
        CourseModule, on_delete=models.SET_NULL, null=True, blank=True, related_name="materials"
    )
    title = models.CharField(max_length=180)
    description = models.CharField(max_length=300, blank=True)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    file = models.FileField(upload_to="courses/materials/", blank=True)
    original_name = models.CharField(max_length=255, blank=True)
    file_size = models.PositiveBigIntegerField(default=0)
    url = models.URLField(max_length=500, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="course_materials_uploaded"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class CourseClassSlot(models.Model):
    """A weekly recurring class in the course timetable (college local time)."""

    class Day(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    class Mode(models.TextChoices):
        OFFLINE = "offline", "Offline"
        ONLINE = "online", "Online"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="class_slots")
    day_of_week = models.PositiveSmallIntegerField(choices=Day.choices)
    starts_at = models.TimeField()
    ends_at = models.TimeField()
    title = models.CharField(max_length=180, blank=True)
    mode = models.CharField(max_length=10, choices=Mode.choices, default=Mode.OFFLINE)
    location = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["day_of_week", "starts_at", "id"]
        constraints = [
            models.CheckConstraint(check=Q(ends_at__gt=F("starts_at")), name="course_slot_end_after_start"),
            models.CheckConstraint(check=Q(day_of_week__lte=6), name="course_slot_valid_day"),
        ]


class CourseChatMessage(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="chat_messages")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_chat_messages"
    )
    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="replies"
    )
    body = models.TextField()
    is_doubt = models.BooleanField(default=False)
    is_resolved = models.BooleanField(default=False)
    is_pinned = models.BooleanField(default=False)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["course", "created_at"], name="course_chat_course_time_idx")]


class CourseChatReaction(models.Model):
    message = models.ForeignKey(CourseChatMessage, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_chat_reactions"
    )
    emoji = models.CharField(max_length=8)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["message", "user", "emoji"], name="unique_course_chat_reaction")
        ]


class CourseTest(models.Model):
    class TestType(models.TextChoices):
        TOPIC = "topic", "Topic test"
        WEEKLY = "weekly", "Weekly test"
        CLASS = "class", "Class test"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="tests")
    # The module this test belongs to; empty for a course-wide test. Published tests that are
    # required count towards that module's completion.
    module = models.ForeignKey(
        CourseModule, on_delete=models.SET_NULL, null=True, blank=True, related_name="tests"
    )
    is_required = models.BooleanField(default=True)
    title = models.CharField(max_length=180)
    test_type = models.CharField(max_length=10, choices=TestType.choices, default=TestType.TOPIC)
    topic = models.CharField(max_length=180, blank=True)
    instructions = models.TextField(blank=True)
    opens_at = models.DateTimeField()
    closes_at = models.DateTimeField()
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    # [{"id": "q_x", "prompt": str, "options": [str, ...], "answer": int, "marks": int}]
    questions = JSONTextField(default=list, blank=True)
    is_published = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="course_tests_created"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["opens_at", "id"]
        constraints = [
            models.CheckConstraint(check=Q(closes_at__gt=F("opens_at")), name="course_test_closes_after_opens"),
            models.CheckConstraint(check=Q(duration_minutes__gte=1), name="course_test_duration_positive"),
        ]

    @property
    def total_marks(self):
        return sum(int(question.get("marks", 0)) for question in (self.questions or []))

    def is_open(self, now=None):
        now = now or timezone.now()
        return self.opens_at <= now <= self.closes_at


class CourseTestAttempt(models.Model):
    test = models.ForeignKey(CourseTest, on_delete=models.CASCADE, related_name="attempts")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_test_attempts"
    )
    answers = JSONTextField(default=dict, blank=True)
    started_at = models.DateTimeField(default=timezone.now)
    submitted_at = models.DateTimeField(null=True, blank=True)
    score = models.PositiveIntegerField(null=True, blank=True)
    max_score = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.UniqueConstraint(fields=["test", "student"], name="unique_course_test_attempt")
        ]


class CourseTask(models.Model):
    """Weekly practical task; students submit screenshots, videos and/or a link."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="tasks")
    # The module this task belongs to; empty for a course-wide task. Published tasks that are
    # required count towards that module's completion.
    module = models.ForeignKey(
        CourseModule, on_delete=models.SET_NULL, null=True, blank=True, related_name="tasks"
    )
    is_required = models.BooleanField(default=True)
    title = models.CharField(max_length=180)
    instructions = models.TextField()
    week_number = models.PositiveSmallIntegerField(null=True, blank=True)
    due_at = models.DateTimeField()
    max_score = models.PositiveSmallIntegerField(default=10)
    accepts_images = models.BooleanField(default=True)
    accepts_videos = models.BooleanField(default=True)
    accepts_links = models.BooleanField(default=True)
    max_files = models.PositiveSmallIntegerField(default=3)
    allow_late = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="course_tasks_created"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_at", "id"]
        constraints = [
            models.CheckConstraint(check=Q(max_score__gte=1), name="course_task_max_score_positive"),
            models.CheckConstraint(
                check=Q(max_files__gte=1) & Q(max_files__lte=10), name="course_task_max_files_range"
            ),
        ]


class CourseTaskSubmission(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        APPROVED = "approved", "Approved"
        NEEDS_CHANGES = "needs_changes", "Needs changes"

    task = models.ForeignKey(CourseTask, on_delete=models.CASCADE, related_name="submissions")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_task_submissions"
    )
    link = models.URLField(max_length=500, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SUBMITTED)
    is_late = models.BooleanField(default=False)
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    feedback = models.TextField(blank=True)
    evaluated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="course_task_evaluations",
    )
    evaluated_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-submitted_at"]
        constraints = [
            models.UniqueConstraint(fields=["task", "student"], name="unique_course_task_submission")
        ]


class CourseTaskFile(models.Model):
    submission = models.ForeignKey(CourseTaskSubmission, on_delete=models.CASCADE, related_name="files")
    file = models.FileField(upload_to="courses/tasks/")
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=80)
    file_size = models.PositiveBigIntegerField(default=0)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["uploaded_at", "id"]


class CourseFeedback(models.Model):
    class Pace(models.TextChoices):
        TOO_SLOW = "too_slow", "Too slow"
        JUST_RIGHT = "just_right", "Just right"
        TOO_FAST = "too_fast", "Too fast"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="feedback_entries")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="course_feedback"
    )
    rating = models.PositiveSmallIntegerField()
    instructor_rating = models.PositiveSmallIntegerField()
    pace = models.CharField(max_length=12, choices=Pace.choices, default=Pace.JUST_RIGHT)
    highlights = models.TextField(blank=True)
    improvements = models.TextField(blank=True)
    would_recommend = models.BooleanField(default=True)
    is_anonymous = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(fields=["course", "student"], name="unique_course_feedback"),
            models.CheckConstraint(check=Q(rating__gte=1) & Q(rating__lte=5), name="course_feedback_rating_range"),
            models.CheckConstraint(
                check=Q(instructor_rating__gte=1) & Q(instructor_rating__lte=5),
                name="course_feedback_instructor_rating_range",
            ),
        ]
