"""Serializers for the Courses module."""

import re
import secrets

from rest_framework import serializers

from .academics import COURSE_BRANCHES, COURSE_YEARS
from .course_models import (
    CourseClassSlot,
    CourseFeedback,
    CourseMaterial,
    CourseModule,
    CourseTask,
    CourseTaskSubmission,
    CourseTest,
)
from .models import Course, User

QUESTION_ID_PATTERN = re.compile(r"^q_[a-z0-9]{8}$")
ROLL_NUMBER_PATTERN = re.compile(r"^[A-Za-z0-9/\-]*$")


def learner_payload(user):
    return {
        "id": user.id,
        "full_name": user.full_name,
        "username": user.username,
        "email": user.email,
        "branch": user.branch,
        "year_of_study": user.year_of_study,
        "roll_number": user.roll_number,
    }


class AcademicProfileSerializer(serializers.Serializer):
    branch = serializers.ChoiceField(choices=COURSE_BRANCHES)
    year_of_study = serializers.ChoiceField(choices=COURSE_YEARS)
    roll_number = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")

    def validate_roll_number(self, value):
        value = value.strip().upper()
        if not ROLL_NUMBER_PATTERN.match(value):
            raise serializers.ValidationError("Use only letters, numbers, slashes, and hyphens.")
        return value


class CourseWorkspaceSerializer(serializers.ModelSerializer):
    resources = serializers.ListField(child=serializers.URLField(), required=False, default=list)
    eligible_branches = serializers.ListField(
        child=serializers.ChoiceField(choices=COURSE_BRANCHES), required=False, default=list
    )
    eligible_years = serializers.ListField(
        child=serializers.ChoiceField(choices=COURSE_YEARS), required=False, default=list
    )
    instructor = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(role=User.Role.LEAD), required=False, allow_null=True
    )
    instructor_detail = serializers.SerializerMethodField()
    banner_download = serializers.SerializerMethodField()
    stats = serializers.SerializerMethodField()
    enrollment = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = [
            "id", "title", "short_description", "description", "resources", "is_published",
            "eligible_branches", "eligible_years", "starts_on", "ends_on", "instructor",
            "instructor_detail", "banner_download", "timetable_published", "chat_locked",
            "created_by", "created_at", "updated_at", "stats", "enrollment",
        ]
        read_only_fields = ["created_by", "created_at", "updated_at"]

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Enter a course name.")
        return value

    def validate_eligible_branches(self, value):
        return [branch for branch in COURSE_BRANCHES if branch in set(value)]

    def validate_eligible_years(self, value):
        return [year for year in COURSE_YEARS if year in set(value)]

    def validate(self, attrs):
        starts_on = attrs.get("starts_on", getattr(self.instance, "starts_on", None))
        ends_on = attrs.get("ends_on", getattr(self.instance, "ends_on", None))
        if starts_on and ends_on and ends_on < starts_on:
            raise serializers.ValidationError({"ends_on": "The course end date must be on or after its start date."})
        return attrs

    def get_instructor_detail(self, obj):
        if not obj.instructor_id:
            return None
        return {"id": obj.instructor.id, "full_name": obj.instructor.full_name}

    def get_banner_download(self, obj):
        return "/api/courses/{}/banner/".format(obj.id) if obj.banner else None

    def get_stats(self, obj):
        return self.context.get("course_stats", {}).get(obj.id, {})

    def get_enrollment(self, obj):
        enrollment = self.context.get("enrollments", {}).get(obj.id)
        if not enrollment:
            return None
        return {"id": enrollment.id, "status": enrollment.status, "created_at": enrollment.created_at}


class CourseModuleSerializer(serializers.ModelSerializer):
    topics = serializers.ListField(
        child=serializers.CharField(max_length=200, allow_blank=True), required=False, default=list, max_length=40
    )
    completed = serializers.SerializerMethodField()
    progress = serializers.SerializerMethodField()

    class Meta:
        model = CourseModule
        fields = ["id", "title", "summary", "topics", "position", "completed", "progress", "created_at", "updated_at"]
        read_only_fields = ["position", "created_at", "updated_at"]

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Enter a module title.")
        return value

    def validate_topics(self, value):
        return [topic.strip() for topic in value if topic.strip()]

    def get_completed(self, obj):
        return obj.id in self.context.get("completed_module_ids", set())

    def get_progress(self, obj):
        """The student's verified progress in this module (see course_completion); None for Leads."""
        result = self.context.get("module_progress", {}).get(obj.id)
        if not result:
            return None
        return {key: result[key] for key in (
            "status", "required_total", "completed_count", "pending_count", "task_total", "test_total",
            "remaining", "message", "completed_at", "last_activity",
        )}


class ModuleActivityMixin:
    """Validates that a task's or test's module belongs to the same course."""

    def validate_module(self, value):
        if value is None:
            return value
        course = self.context.get("course") or getattr(self.instance, "course", None)
        if course is None or value.course_id != course.id:
            raise serializers.ValidationError("Choose a module from this course.")
        return value


class CourseMaterialSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()
    uploaded_by_name = serializers.CharField(source="uploaded_by.full_name", read_only=True)

    class Meta:
        model = CourseMaterial
        fields = [
            "id", "module", "title", "description", "kind", "url", "original_name",
            "file_size", "download_url", "uploaded_by_name", "created_at",
        ]
        read_only_fields = ["kind", "url", "original_name", "file_size", "created_at"]

    def get_download_url(self, obj):
        if obj.kind == CourseMaterial.Kind.FILE:
            return "/api/course-materials/{}/download/".format(obj.id)
        return obj.url


class CourseClassSlotSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseClassSlot
        fields = ["id", "day_of_week", "starts_at", "ends_at", "title", "mode", "location", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def validate(self, attrs):
        starts_at = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        ends_at = attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        if starts_at and ends_at and ends_at <= starts_at:
            raise serializers.ValidationError({"ends_at": "The class must end after it starts."})
        return attrs


class CourseTestQuestionSerializer(serializers.Serializer):
    id = serializers.CharField(required=False, allow_blank=True)
    prompt = serializers.CharField(max_length=2000)
    options = serializers.ListField(
        child=serializers.CharField(max_length=500), min_length=2, max_length=6
    )
    answer = serializers.IntegerField(min_value=0)
    marks = serializers.IntegerField(min_value=1, max_value=100, default=1)

    def validate(self, attrs):
        # Partial updates of a test must still send complete questions.
        missing = [key for key in ("prompt", "options", "answer") if key not in attrs]
        if missing:
            raise serializers.ValidationError({missing[0]: "This field is required."})
        attrs.setdefault("marks", 1)
        attrs["prompt"] = attrs["prompt"].strip()
        attrs["options"] = [option.strip() for option in attrs["options"]]
        if not attrs["prompt"]:
            raise serializers.ValidationError({"prompt": "Enter the question."})
        if any(not option for option in attrs["options"]):
            raise serializers.ValidationError({"options": "Every option needs text."})
        if len({option.casefold() for option in attrs["options"]}) != len(attrs["options"]):
            raise serializers.ValidationError({"options": "Options in a question must be different."})
        if attrs["answer"] >= len(attrs["options"]):
            raise serializers.ValidationError({"answer": "Choose which option is correct."})
        return attrs


class CourseTestSerializer(ModuleActivityMixin, serializers.ModelSerializer):
    questions = CourseTestQuestionSerializer(many=True, required=False)
    total_marks = serializers.IntegerField(read_only=True)
    question_count = serializers.SerializerMethodField()

    class Meta:
        model = CourseTest
        fields = [
            "id", "module", "is_required", "title", "test_type", "topic", "instructions", "opens_at", "closes_at",
            "duration_minutes", "questions", "is_published", "total_marks", "question_count",
            "created_at", "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_question_count(self, obj):
        return len(obj.questions or [])

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Enter a test title.")
        return value

    def validate_duration_minutes(self, value):
        if value < 1 or value > 300:
            raise serializers.ValidationError("Duration must be from 1 to 300 minutes.")
        return value

    def validate_questions(self, value):
        if len(value) > 100:
            raise serializers.ValidationError("A test can have at most 100 questions.")
        seen = set()
        cleaned = []
        for question in value:
            question_id = question.get("id") or ""
            while not QUESTION_ID_PATTERN.match(question_id) or question_id in seen:
                question_id = "q_{}".format(secrets.token_hex(4))
            seen.add(question_id)
            cleaned.append({
                "id": question_id,
                "prompt": question["prompt"],
                "options": question["options"],
                "answer": question["answer"],
                "marks": question["marks"],
            })
        return cleaned

    def validate(self, attrs):
        opens_at = attrs.get("opens_at", getattr(self.instance, "opens_at", None))
        closes_at = attrs.get("closes_at", getattr(self.instance, "closes_at", None))
        if opens_at and closes_at and closes_at <= opens_at:
            raise serializers.ValidationError({"closes_at": "The test must close after it opens."})
        questions = attrs.get("questions", getattr(self.instance, "questions", None) or [])
        published = attrs.get("is_published", getattr(self.instance, "is_published", False))
        if published and not questions:
            raise serializers.ValidationError({"questions": "Add at least one question before publishing."})
        return attrs


class CourseTaskSerializer(ModuleActivityMixin, serializers.ModelSerializer):
    class Meta:
        model = CourseTask
        fields = [
            "id", "module", "is_required", "title", "instructions", "week_number", "due_at", "max_score",
            "accepts_images", "accepts_videos", "accepts_links", "max_files",
            "allow_late", "is_published", "created_at", "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def validate_title(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Enter a task title.")
        return value

    def validate_max_score(self, value):
        if value < 1 or value > 1000:
            raise serializers.ValidationError("Maximum score must be from 1 to 1000.")
        return value

    def validate_max_files(self, value):
        if value < 1 or value > 10:
            raise serializers.ValidationError("Allow from 1 to 10 files.")
        return value

    def validate_week_number(self, value):
        if value is not None and (value < 1 or value > 52):
            raise serializers.ValidationError("Week number must be from 1 to 52.")
        return value

    def validate(self, attrs):
        def current(name, default=True):
            return attrs.get(name, getattr(self.instance, name, default))

        if not (current("accepts_images") or current("accepts_videos") or current("accepts_links")):
            raise serializers.ValidationError("Accept at least one submission type: screenshots, videos, or a link.")
        return attrs


class CourseTaskReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[CourseTaskSubmission.Status.APPROVED, CourseTaskSubmission.Status.NEEDS_CHANGES]
    )
    score = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    feedback = serializers.CharField(max_length=5000, required=False, allow_blank=True, default="")


class CourseFeedbackSerializer(serializers.ModelSerializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    instructor_rating = serializers.IntegerField(min_value=1, max_value=5)
    highlights = serializers.CharField(max_length=3000, required=False, allow_blank=True, default="")
    improvements = serializers.CharField(max_length=3000, required=False, allow_blank=True, default="")

    class Meta:
        model = CourseFeedback
        fields = [
            "id", "rating", "instructor_rating", "pace", "highlights", "improvements",
            "would_recommend", "is_anonymous", "created_at", "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]
