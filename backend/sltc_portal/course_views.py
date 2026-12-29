"""API views for the Courses module.

Access rules (enforced here, never only in the UI):
* Leads can manage every course.
* Students only reach a course that is published and assigned to their confirmed
  branch and year (``Course.is_eligible``). Their branch and year are confirmed once
  and can then only be changed by a Lead.
* Uploaded files are private and served through permission-checked endpoints.
"""

import os
import secrets
from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from .certificate_render import freeze_design
from .certificate_signatories import COURSE_ROLES, attach_signatories, legacy_fields, parse_signatories
from .certificate_templates import design_choice
from .academics import COURSE_BRANCHES, COURSE_YEARS, has_academic_profile
from .course_models import (
    CourseChatMessage,
    CourseChatReaction,
    CourseClassSlot,
    CourseFeedback,
    CourseMaterial,
    CourseModule,
    CourseModuleCompletion,
    CourseTask,
    CourseTaskFile,
    CourseTaskSubmission,
    CourseTest,
    CourseTestAttempt,
)
from .course_serializers import (
    AcademicProfileSerializer,
    CourseClassSlotSerializer,
    CourseFeedbackSerializer,
    CourseMaterialSerializer,
    CourseModuleSerializer,
    CourseTaskReviewSerializer,
    CourseTaskSerializer,
    CourseTestSerializer,
    CourseWorkspaceSerializer,
    learner_payload,
)
from .course_completion import NO_ACTIVITIES_MESSAGE, recalculate, recalculate_modules
from .curriculum_import import CurriculumReadError, extract_curriculum
from .models import Certificate, CertificateAudit, Course, Enrollment, HackathonFeedbackResponse, User
from .permissions import IsLead
from .serializers import EnrollmentSerializer, EnrollmentUpdateSerializer
from .views import CERTIFICATE_COLLEGE_NAME, certificate_file_response, reopen_course_completion

MB = 1024 * 1024
TEST_SUBMIT_GRACE = timedelta(seconds=30)
CHAT_REACTIONS = ["👍", "❤️", "🎉", "💡", "🙌"]
CHAT_MESSAGE_LIMIT = 400

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
VIDEO_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
MATERIAL_TYPES = {
    ".pdf": "application/pdf",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".zip": "application/zip",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".py": "text/x-python",
    ".ipynb": "application/x-ipynb+json",
    **IMAGE_TYPES,
}
IMAGE_LIMIT = 10 * MB
VIDEO_LIMIT = 50 * MB
MATERIAL_LIMIT = 25 * MB
BANNER_LIMIT = 5 * MB
CURRICULUM_TYPES = {".pdf": "application/pdf"}
CURRICULUM_LIMIT = 15 * MB
CURRICULUM_IMPORT_LIMIT = 60


# --------------------------------------------------------------------------- helpers


def is_lead(user):
    return user.is_authenticated and user.role == User.Role.LEAD


def require_lead(user):
    if not is_lead(user):
        raise PermissionDenied("Lead access is required for this action.")


def can_manage_course(user, course):
    """Leads see student work only for courses they created or instruct (superusers for all)."""
    if not is_lead(user):
        return False
    return user.is_superuser or user.id in (course.created_by_id, course.instructor_id)


def require_course_manager(user, course):
    require_lead(user)
    if not can_manage_course(user, course):
        raise PermissionDenied("Only this course's creator or instructor can manage its students and certificates.")


def can_manage_course_certificate(user, certificate):
    """Course certificates follow the course's own rules: its creator, its instructor or a superuser."""
    return bool(certificate.course_id) and can_manage_course(user, certificate.course)


def managed_course_certificate(request, pk):
    require_lead(request.user)
    certificate = get_object_or_404(Certificate.objects.select_related("course"), pk=pk, course__isnull=False)
    if not can_manage_course_certificate(request.user, certificate):
        raise Http404  # another Lead's course: do not reveal that the certificate exists
    return certificate


def require_student(user):
    if not (user.is_authenticated and user.role == User.Role.STUDENT):
        raise PermissionDenied("Student access is required for this action.")


def check_course_access(course, user):
    """Raise unless ``user`` may use this course (Lead, or eligible student)."""
    if is_lead(user):
        return
    if user.role != User.Role.STUDENT or not course.is_published:
        raise Http404
    if not has_academic_profile(user):
        raise PermissionDenied("Confirm your branch and year to access courses.")
    if not course.is_eligible(user):
        raise PermissionDenied("This course is not assigned to your branch and year.")


def load_course(request, pk, *, start=False):
    course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
    check_course_access(course, request.user)
    if start and request.user.role == User.Role.STUDENT:
        # Opening any part of the course records that the student has started it.
        Enrollment.objects.get_or_create(user=request.user, course=course)
    return course


def learner_queryset(course):
    """Students whose confirmed branch and year match the course assignment."""
    students = User.objects.filter(role=User.Role.STUDENT, is_active=True).exclude(branch="").filter(
        year_of_study__isnull=False
    )
    if course.eligible_branches:
        students = students.filter(branch__in=course.eligible_branches)
    if course.eligible_years:
        students = students.filter(year_of_study__in=course.eligible_years)
    return students.order_by("full_name", "username")


def file_head(uploaded, size=16):
    uploaded.seek(0)
    head = uploaded.read(size)
    uploaded.seek(0)
    return head


def signature_matches(extension, head):
    if extension == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if extension in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if extension == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if extension in (".mp4", ".mov"):
        return head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip")
    if extension == ".webm":
        return head.startswith(b"\x1a\x45\xdf\xa3")
    if extension == ".pdf":
        return head.startswith(b"%PDF-")
    if extension in (".docx", ".pptx", ".xlsx", ".zip"):
        return head.startswith(b"PK\x03\x04")
    if extension in (".doc", ".ppt", ".xls"):
        return head.startswith(b"\xd0\xcf\x11\xe0")
    # Plain-text formats (.txt, .md, .csv, .py, .ipynb) must not contain binary data.
    return b"\x00" not in head


def validate_upload(uploaded, allowed_types, limit, label="file"):
    extension = os.path.splitext(uploaded.name or "")[1].lower()
    if extension not in allowed_types:
        raise ValidationError({label: "{} files are not accepted here.".format(extension.upper() or "These")})
    if uploaded.size <= 0 or uploaded.size > limit:
        raise ValidationError({label: "{} must be non-empty and no larger than {} MB.".format(
            uploaded.name, limit // MB)})
    if not signature_matches(extension, file_head(uploaded)):
        raise ValidationError({label: "{} does not look like a valid {} file.".format(
            uploaded.name, extension.upper().lstrip("."))})
    return extension, allowed_types[extension]


def private_file_response(field, filename, content_type, inline=False):
    if not field:
        raise Http404
    try:
        field.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404
    response = FileResponse(field, as_attachment=not inline, filename=filename, content_type=content_type)
    response["Cache-Control"] = "private, no-store"
    return response


def delete_stored_file(field):
    if field:
        try:
            field.delete(save=False)
        except OSError:
            pass


def course_context(request, courses):
    """Per-course counts (and the student's enrollment) for course cards."""
    ids = [course.id for course in courses]
    lead = is_lead(request.user)
    stats = {course_id: {} for course_id in ids}

    def merge(key, rows):
        for row in rows:
            stats[row["course_id"]][key] = row["total"]

    if ids:
        merge("modules", CourseModule.objects.filter(course_id__in=ids).values("course_id").annotate(total=Count("id")))
        merge("materials", CourseMaterial.objects.filter(course_id__in=ids).values("course_id").annotate(total=Count("id")))
        merge("classes", CourseClassSlot.objects.filter(course_id__in=ids).values("course_id").annotate(total=Count("id")))
        tests = CourseTest.objects.filter(course_id__in=ids)
        tasks = CourseTask.objects.filter(course_id__in=ids)
        if not lead:
            tests = tests.filter(is_published=True)
            tasks = tasks.filter(is_published=True)
        merge("tests", tests.values("course_id").annotate(total=Count("id")))
        merge("tasks", tasks.values("course_id").annotate(total=Count("id")))
        if lead:
            merge("started", Enrollment.objects.filter(course_id__in=ids).values("course_id").annotate(total=Count("id")))
            cohorts = list(
                User.objects.filter(role=User.Role.STUDENT, is_active=True)
                .exclude(branch="").filter(year_of_study__isnull=False)
                .values_list("branch", "year_of_study")
            )
            for course in courses:
                stats[course.id]["learners"] = sum(
                    1 for branch, year in cohorts
                    if (not course.eligible_branches or branch in course.eligible_branches)
                    and (not course.eligible_years or year in course.eligible_years)
                )
    for course_id in ids:
        for key in ("modules", "materials", "classes", "tests", "tasks"):
            stats[course_id].setdefault(key, 0)
        if lead:
            stats[course_id].setdefault("started", 0)
    context = {"request": request, "course_stats": stats}
    if request.user.role == User.Role.STUDENT and ids:
        context["enrollments"] = {
            enrollment.course_id: enrollment
            for enrollment in Enrollment.objects.filter(user=request.user, course_id__in=ids)
        }
    return context


def serialize_course(request, course):
    return CourseWorkspaceSerializer(course, context=course_context(request, [course])).data


# --------------------------------------------------------------------------- courses


class CourseListCreateView(APIView):
    def get(self, request):
        user = request.user
        courses = Course.objects.select_related("instructor").order_by("-created_at")
        if is_lead(user):
            courses = list(courses)
        elif user.role == User.Role.STUDENT and has_academic_profile(user):
            courses = [course for course in courses.filter(is_published=True) if course.is_eligible(user)]
        else:
            courses = []
        return Response(CourseWorkspaceSerializer(courses, many=True, context=course_context(request, courses)).data)

    def post(self, request):
        require_lead(request.user)
        serializer = CourseWorkspaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        extra = {"created_by": request.user}
        if "instructor" not in serializer.validated_data:
            extra["instructor"] = request.user
        course = serializer.save(**extra)
        return Response(serialize_course(request, course), status=status.HTTP_201_CREATED)


class CourseDetailView(APIView):
    def get(self, request, pk):
        return Response(serialize_course(request, load_course(request, pk)))

    def patch(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        serializer = CourseWorkspaceSerializer(course, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        course = serializer.save()
        return Response(serialize_course(request, course))

    def delete(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        files = [course.banner] + [material.file for material in course.materials.all()]
        files += [item.file for item in CourseTaskFile.objects.filter(submission__task__course=course)]
        course.delete()
        for field in files:
            delete_stored_file(field)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CourseBannerView(APIView):
    def get(self, request, pk):
        course = load_course(request, pk)
        if not course.banner:
            raise Http404
        extension = os.path.splitext(course.banner.name)[1].lower()
        return private_file_response(
            course.banner, os.path.basename(course.banner.name), IMAGE_TYPES.get(extension, "image/png"), inline=True
        )

    def post(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        uploaded = request.FILES.get("banner")
        if not uploaded:
            raise ValidationError({"banner": "Choose a banner image."})
        validate_upload(uploaded, IMAGE_TYPES, BANNER_LIMIT, "banner")
        previous = course.banner.name if course.banner else ""
        course.banner.save(os.path.basename(uploaded.name), uploaded, save=True)
        if previous and previous != course.banner.name:
            course.banner.storage.delete(previous)
        return Response(serialize_course(request, course))

    def delete(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        delete_stored_file(course.banner)
        course.banner = ""
        course.save(update_fields=["banner", "updated_at"])
        return Response(serialize_course(request, course))


class CourseEnrollView(APIView):
    """Starts the course for an eligible student (idempotent)."""

    def post(self, request, pk):
        require_student(request.user)
        course = load_course(request, pk)
        enrollment, created = Enrollment.objects.get_or_create(user=request.user, course=course)
        return Response(
            EnrollmentSerializer(enrollment).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class EnrollmentListView(generics.ListAPIView):
    serializer_class = EnrollmentSerializer
    permission_classes = [permissions.IsAuthenticated, IsLead]
    queryset = Enrollment.objects.select_related("user", "course")


class EnrollmentDetailView(generics.RetrieveUpdateAPIView):
    """Students can read their own enrollment; only Leads change completion status."""

    serializer_class = EnrollmentUpdateSerializer

    def get_permissions(self):
        if self.request.method not in permissions.SAFE_METHODS:
            return [permissions.IsAuthenticated(), IsLead()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = Enrollment.objects.select_related("course", "user")
        if self.request.user.role == User.Role.STUDENT:
            return queryset.filter(user=self.request.user)
        if self.request.user.role == User.Role.LEAD:
            return queryset
        return queryset.none()


# --------------------------------------------------------------------------- access control


def academic_profile_payload(user):
    return {
        "branch": user.branch,
        "year_of_study": user.year_of_study,
        "roll_number": user.roll_number,
        "is_confirmed": has_academic_profile(user),
    }


class CourseAccessView(APIView):
    """Branch & year verification that gates every student course feature."""

    def get(self, request):
        return Response({
            "profile": academic_profile_payload(request.user),
            "branches": COURSE_BRANCHES,
            "years": COURSE_YEARS,
        })

    def post(self, request):
        require_student(request.user)
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=request.user.pk)
            if has_academic_profile(user):
                raise ValidationError({
                    "detail": "Your branch and year are already confirmed. Ask an SLTC Lead if they need to be corrected."
                })
            serializer = AcademicProfileSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            user.branch = serializer.validated_data["branch"]
            user.year_of_study = serializer.validated_data["year_of_study"]
            user.roll_number = serializer.validated_data.get("roll_number", "")
            user.save(update_fields=["branch", "year_of_study", "roll_number"])
        return Response({
            "profile": academic_profile_payload(user),
            "branches": COURSE_BRANCHES,
            "years": COURSE_YEARS,
        })


class CourseLearnerSearchView(APIView):
    """Lead lookup of students to review or correct their branch and year."""

    def get(self, request):
        require_lead(request.user)
        query = request.query_params.get("search", "").strip()
        students = User.objects.filter(role=User.Role.STUDENT).order_by("full_name", "username")
        if query:
            students = students.filter(
                Q(full_name__icontains=query) | Q(username__icontains=query)
                | Q(email__icontains=query) | Q(roll_number__icontains=query)
            )
        return Response([learner_payload(student) for student in students[:25]])


class CourseLearnerAccessView(APIView):
    def patch(self, request, pk):
        require_lead(request.user)
        student = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)
        serializer = AcademicProfileSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        for key in ("branch", "year_of_study", "roll_number"):
            if key in request.data and key in serializer.validated_data:
                setattr(student, key, serializer.validated_data[key])
        student.save(update_fields=["branch", "year_of_study", "roll_number"])
        return Response(learner_payload(student))


class CourseInstructorListView(APIView):
    def get(self, request):
        require_lead(request.user)
        leads = User.objects.filter(role=User.Role.LEAD, is_active=True).order_by("full_name")
        return Response([{"id": lead.id, "full_name": lead.full_name} for lead in leads])


# --------------------------------------------------------------------------- curriculum


class CourseModuleListView(APIView):
    def get(self, request, pk):
        course = load_course(request, pk, start=True)
        context = {}
        if request.user.role == User.Role.STUDENT:
            results = recalculate(course, [request.user.id])
            context = {
                "module_progress": {module_id: result for (module_id, _), result in results.items()},
                "completed_module_ids": {
                    module_id for (module_id, _), result in results.items() if result["status"] == "completed"
                },
            }
        return Response(CourseModuleSerializer(course.modules.all(), many=True, context=context).data)

    def post(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        serializer = CourseModuleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        position = (course.modules.aggregate(top=Max("position"))["top"] or 0) + 1
        module = serializer.save(course=course, position=position)
        return Response(CourseModuleSerializer(module).data, status=status.HTTP_201_CREATED)


class CourseModuleReorderView(APIView):
    def post(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        order = request.data.get("order")
        existing = list(course.modules.values_list("id", flat=True))
        if not isinstance(order, list) or sorted(order) != sorted(existing):
            raise ValidationError({"order": "Send every module of this course exactly once."})
        with transaction.atomic():
            for position, module_id in enumerate(order, start=1):
                CourseModule.objects.filter(pk=module_id, course=course).update(position=position)
        return Response(CourseModuleSerializer(course.modules.all(), many=True).data)


class CourseModuleDetailView(APIView):
    def patch(self, request, pk):
        require_lead(request.user)
        module = get_object_or_404(CourseModule, pk=pk)
        serializer = CourseModuleSerializer(module, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(CourseModuleSerializer(serializer.save()).data)

    def delete(self, request, pk):
        require_lead(request.user)
        get_object_or_404(CourseModule, pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def module_progress_payload(result):
    return {key: result[key] for key in (
        "status", "required_total", "completed_count", "pending_count", "task_total", "test_total",
        "under_review", "remaining", "message", "completed_at", "last_activity", "items",
    )}


class CourseModuleCompletionView(APIView):
    """Module completion is verified, never self-reported.

    POST re-checks the module's published, required tasks and tests for the signed-in student and
    returns the result: 200 when the module is completed, 400 with what is still missing otherwise.
    Nothing the client sends can mark a module completed.
    """

    def post(self, request, pk):
        require_student(request.user)
        module = get_object_or_404(CourseModule.objects.select_related("course"), pk=pk)
        course = load_course(request, module.course_id, start=True)
        result = recalculate(course, [request.user.id], [module.id])[(module.id, request.user.id)]
        payload = {"module": module.id, "completed": result["status"] == "completed", **module_progress_payload(result)}
        if result["status"] == "completed":
            return Response(payload)
        if result["status"] == "no_activities":
            payload["detail"] = NO_ACTIVITIES_MESSAGE
        else:
            payload["detail"] = "Complete the remaining activities first: {}.".format(", ".join(result["remaining"]))
        return Response(payload, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        require_student(request.user)
        raise ValidationError({"detail": "Module completion is updated automatically from your submissions."})


class CourseModuleActivitiesView(APIView):
    """A student's tasks and tests for one module, with their progress and the module's materials."""

    def get(self, request, pk):
        require_student(request.user)
        module = get_object_or_404(CourseModule.objects.select_related("course"), pk=pk)
        course = load_course(request, module.course_id, start=True)
        now = timezone.now()
        result = recalculate(course, [request.user.id], [module.id], now)[(module.id, request.user.id)]
        tasks = list(course.tasks.filter(module=module, is_published=True))
        submissions = {
            submission.task_id: submission
            for submission in CourseTaskSubmission.objects.filter(
                task__in=tasks, student=request.user
            ).select_related("evaluated_by").prefetch_related("files")
        }
        task_rows = []
        for task in tasks:
            data = CourseTaskSerializer(task).data
            data["state"] = task_state(task, submissions.get(task.id), now)
            data["submission"] = submission_payload(submissions[task.id]) if task.id in submissions else None
            task_rows.append(data)
        tests = list(course.tests.filter(module=module, is_published=True))
        attempts = {
            attempt.test_id: attempt
            for attempt in CourseTestAttempt.objects.filter(test__in=tests, student=request.user).select_related("test")
        }
        materials = CourseMaterialSerializer(course.materials.filter(module=module), many=True).data
        return Response({
            "module": {"id": module.id, "title": module.title, "summary": module.summary, "topics": module.topics,
                       "position": list(course.modules.values_list("id", flat=True)).index(module.id) + 1},
            "progress": module_progress_payload(result),
            "tasks": task_rows,
            "tests": [student_test_payload(test, attempts.get(test.id), now) for test in tests],
            "materials": materials,
        })


class CourseMaterialListView(APIView):
    def get(self, request, pk):
        course = load_course(request, pk, start=True)
        materials = course.materials.select_related("uploaded_by")
        return Response(CourseMaterialSerializer(materials, many=True).data)

    def post(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        uploaded = request.FILES.get("file")
        title = str(request.data.get("title") or "").strip()
        description = str(request.data.get("description") or "").strip()[:300]
        module = None
        if request.data.get("module"):
            module = get_object_or_404(CourseModule, pk=request.data.get("module"), course=course)
        if uploaded:
            validate_upload(uploaded, MATERIAL_TYPES, MATERIAL_LIMIT)
            material = CourseMaterial(
                course=course, module=module, kind=CourseMaterial.Kind.FILE,
                title=(title or os.path.splitext(os.path.basename(uploaded.name))[0])[:180],
                description=description, original_name=os.path.basename(uploaded.name)[:255],
                file_size=uploaded.size, uploaded_by=request.user,
            )
            material.file.save(os.path.basename(uploaded.name), uploaded, save=False)
            material.save()
        else:
            url = str(request.data.get("url") or "").strip()
            from django.core.validators import URLValidator
            from django.core.exceptions import ValidationError as DjangoValidationError
            try:
                URLValidator(schemes=["http", "https"])(url)
            except DjangoValidationError:
                raise ValidationError({"url": "Enter a full link starting with http:// or https://, or choose a file."})
            if not title:
                raise ValidationError({"title": "Give this link a title."})
            material = CourseMaterial.objects.create(
                course=course, module=module, kind=CourseMaterial.Kind.LINK, title=title[:180],
                description=description, url=url[:500], uploaded_by=request.user,
            )
        return Response(CourseMaterialSerializer(material).data, status=status.HTTP_201_CREATED)


class CourseMaterialDetailView(APIView):
    def patch(self, request, pk):
        require_lead(request.user)
        material = get_object_or_404(CourseMaterial, pk=pk)
        if "title" in request.data:
            title = str(request.data.get("title") or "").strip()
            if not title:
                raise ValidationError({"title": "Enter a title."})
            material.title = title[:180]
        if "description" in request.data:
            material.description = str(request.data.get("description") or "").strip()[:300]
        if "module" in request.data:
            module_id = request.data.get("module")
            material.module = (
                get_object_or_404(CourseModule, pk=module_id, course_id=material.course_id) if module_id else None
            )
        material.save()
        return Response(CourseMaterialSerializer(material).data)

    def delete(self, request, pk):
        require_lead(request.user)
        material = get_object_or_404(CourseMaterial, pk=pk)
        stored = material.file
        material.delete()
        delete_stored_file(stored)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CourseMaterialDownloadView(APIView):
    def get(self, request, pk):
        material = get_object_or_404(CourseMaterial, pk=pk, kind=CourseMaterial.Kind.FILE)
        load_course(request, material.course_id)
        extension = os.path.splitext(material.original_name)[1].lower()
        return private_file_response(
            material.file, material.original_name, MATERIAL_TYPES.get(extension, "application/octet-stream")
        )


# --------------------------------------------------------------------------- curriculum PDF auto-fill


def first_error(errors):
    """The first readable message from a serializer's nested ``errors``."""
    if isinstance(errors, dict):
        for value in errors.values():
            return first_error(value)
    if isinstance(errors, (list, tuple)) and errors:
        return first_error(errors[0])
    return str(errors)


def imported_task_due_at(course, sequence):
    """End of week ``sequence`` (23:59 local time), counted from the course start date or today."""
    start = course.starts_on or timezone.localdate()
    day = start + timedelta(days=7 * min(max(sequence, 1), 52) - 1)
    return timezone.make_aware(datetime.combine(day, time(23, 59)))


class CourseCurriculumExtractView(APIView):
    """Read a curriculum PDF and suggest course details, modules and tasks. Nothing is stored."""

    def post(self, request):
        require_lead(request.user)
        uploaded = request.FILES.get("file")
        if not uploaded:
            raise ValidationError({"file": "Choose the curriculum PDF to read."})
        validate_upload(uploaded, CURRICULUM_TYPES, CURRICULUM_LIMIT)
        uploaded.seek(0)
        try:
            suggestions = extract_curriculum(uploaded.read(), os.path.basename(uploaded.name or ""))
        except CurriculumReadError as error:
            raise ValidationError({"file": str(error)})
        return Response(suggestions)


class CourseCurriculumImportView(APIView):
    """Create the modules and draft weekly tasks a Lead accepted from a curriculum PDF.

    Modules are appended after the course's existing modules. Tasks are saved as drafts,
    due at the end of their week, so the Lead checks the dates before publishing them.
    """

    def post(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        modules = request.data.get("modules") or []
        tasks = request.data.get("tasks") or []
        if not isinstance(modules, list) or not isinstance(tasks, list):
            raise ValidationError({"detail": "Send the modules and tasks to import as lists."})
        if not modules and not tasks:
            raise ValidationError({"detail": "Choose at least one module or task to import."})
        if len(modules) > CURRICULUM_IMPORT_LIMIT or len(tasks) > CURRICULUM_IMPORT_LIMIT:
            raise ValidationError({"detail": "Import up to {} modules and {} tasks at a time.".format(
                CURRICULUM_IMPORT_LIMIT, CURRICULUM_IMPORT_LIMIT)})

        module_serializers = []
        for index, item in enumerate(modules, start=1):
            if not isinstance(item, dict):
                raise ValidationError({"modules": "Module {} is not valid.".format(index)})
            serializer = CourseModuleSerializer(data={
                "title": item.get("title") or "",
                "summary": item.get("summary") or "",
                "topics": item.get("topics") or [],
            })
            if not serializer.is_valid():
                raise ValidationError({"modules": "Module {}: {}".format(index, first_error(serializer.errors))})
            module_serializers.append(serializer)

        task_serializers = []
        for index, item in enumerate(tasks, start=1):
            if not isinstance(item, dict):
                raise ValidationError({"tasks": "Task {} is not valid.".format(index)})
            try:
                sequence = int(item.get("number") or item.get("week_number") or index)
            except (TypeError, ValueError):
                sequence = index
            serializer = CourseTaskSerializer(data={
                "title": item.get("title") or "",
                "instructions": item.get("instructions") or "",
                "week_number": item.get("week_number"),
                "due_at": imported_task_due_at(course, sequence),
                "is_published": False,
            })
            if not serializer.is_valid():
                raise ValidationError({"tasks": "Task {}: {}".format(index, first_error(serializer.errors))})
            task_serializers.append(serializer)

        with transaction.atomic():
            position = course.modules.aggregate(top=Max("position"))["top"] or 0
            created_modules = [
                serializer.save(course=course, position=position + offset)
                for offset, serializer in enumerate(module_serializers, start=1)
            ]
            created_tasks = [serializer.save(course=course, created_by=request.user) for serializer in task_serializers]
        return Response({
            "modules_created": len(created_modules),
            "tasks_created": len(created_tasks),
            "tasks_counted_from": (course.starts_on or timezone.localdate()).isoformat(),
        }, status=status.HTTP_201_CREATED)


# --------------------------------------------------------------------------- timetable


class CourseTimetableView(APIView):
    def get(self, request, pk):
        course = load_course(request, pk, start=True)
        visible = is_lead(request.user) or course.timetable_published
        slots = course.class_slots.all() if visible else []
        return Response({
            "published": course.timetable_published,
            "starts_on": course.starts_on,
            "ends_on": course.ends_on,
            "slots": CourseClassSlotSerializer(slots, many=True).data,
        })

    def post(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        serializer = CourseClassSlotSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(CourseClassSlotSerializer(serializer.save(course=course)).data, status=status.HTTP_201_CREATED)


class CourseTimetableSlotView(APIView):
    def patch(self, request, pk):
        require_lead(request.user)
        slot = get_object_or_404(CourseClassSlot, pk=pk)
        serializer = CourseClassSlotSerializer(slot, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(CourseClassSlotSerializer(serializer.save()).data)

    def delete(self, request, pk):
        require_lead(request.user)
        get_object_or_404(CourseClassSlot, pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- classroom chat


class CourseChatThrottle(UserRateThrottle):
    scope = "course_chat"
    rate = "40/minute"


def serialize_chat_messages(messages, user):
    lead = is_lead(user)
    rows = []
    for message in messages:
        counts = {}
        mine = set()
        for reaction in message.reactions.all():
            counts[reaction.emoji] = counts.get(reaction.emoji, 0) + 1
            if reaction.user_id == user.id:
                mine.add(reaction.emoji)
        rows.append({
            "id": message.id,
            "parent": message.parent_id,
            "author": {
                "id": message.author_id,
                "full_name": message.author.full_name,
                "role": message.author.role,
            },
            "body": "" if message.is_deleted else message.body,
            "is_doubt": message.is_doubt,
            "is_resolved": message.is_resolved,
            "is_pinned": message.is_pinned,
            "is_deleted": message.is_deleted,
            "created_at": message.created_at,
            "reactions": [
                {"emoji": emoji, "count": counts[emoji], "reacted": emoji in mine}
                for emoji in CHAT_REACTIONS if emoji in counts
            ],
            "can_delete": not message.is_deleted and (lead or message.author_id == user.id),
            "can_resolve": message.is_doubt and not message.is_deleted and (lead or message.author_id == user.id),
        })
    return rows


def chat_payload(course, user):
    recent = list(
        course.chat_messages.order_by("-created_at", "-id").values_list("id", flat=True)[:CHAT_MESSAGE_LIMIT]
    )
    messages = CourseChatMessage.objects.filter(pk__in=recent).select_related("author").prefetch_related(
        "reactions"
    ).order_by("created_at", "id")
    return {
        "locked": course.chat_locked,
        "reactions": CHAT_REACTIONS,
        "messages": serialize_chat_messages(messages, user),
    }


class CourseChatView(APIView):
    def get_throttles(self):
        return [CourseChatThrottle()] if self.request.method == "POST" else []

    def get(self, request, pk):
        course = load_course(request, pk, start=True)
        return Response(chat_payload(course, request.user))

    def post(self, request, pk):
        course = load_course(request, pk, start=True)
        if course.chat_locked and not is_lead(request.user):
            raise PermissionDenied("The instructor has paused the classroom chat.")
        body = str(request.data.get("body") or "").strip()
        if not body:
            raise ValidationError({"body": "Write a message before sending."})
        if len(body) > 2000:
            raise ValidationError({"body": "Messages can be at most 2000 characters."})
        parent = None
        if request.data.get("parent"):
            parent = get_object_or_404(CourseChatMessage, pk=request.data.get("parent"), course=course)
            if parent.parent_id:
                parent = parent.parent
            if parent.is_deleted:
                raise ValidationError({"parent": "You cannot reply to a deleted message."})
        CourseChatMessage.objects.create(
            course=course, author=request.user, parent=parent, body=body,
            is_doubt=bool(request.data.get("is_doubt")) and parent is None,
        )
        return Response(chat_payload(course, request.user), status=status.HTTP_201_CREATED)


class CourseChatMessageView(APIView):
    def patch(self, request, pk):
        message = get_object_or_404(CourseChatMessage.objects.select_related("course"), pk=pk)
        course = load_course(request, message.course_id)
        lead = is_lead(request.user)
        if message.is_deleted:
            raise ValidationError({"detail": "This message was deleted."})
        updates = []
        if "is_pinned" in request.data:
            if not lead:
                raise PermissionDenied("Only the course Lead can pin messages.")
            if message.parent_id:
                raise ValidationError({"is_pinned": "Only main messages can be pinned."})
            message.is_pinned = bool(request.data.get("is_pinned"))
            updates.append("is_pinned")
        if "is_resolved" in request.data:
            if not message.is_doubt:
                raise ValidationError({"is_resolved": "Only doubts can be marked as resolved."})
            if not (lead or message.author_id == request.user.id):
                raise PermissionDenied("Only the Lead or the student who asked can resolve this doubt.")
            message.is_resolved = bool(request.data.get("is_resolved"))
            updates.append("is_resolved")
        if updates:
            message.save(update_fields=updates + ["updated_at"])
        return Response(chat_payload(course, request.user))

    def delete(self, request, pk):
        message = get_object_or_404(CourseChatMessage, pk=pk)
        course = load_course(request, message.course_id)
        if not (is_lead(request.user) or message.author_id == request.user.id):
            raise PermissionDenied("You can only delete your own messages.")
        message.is_deleted = True
        message.is_pinned = False
        message.body = ""
        message.save(update_fields=["is_deleted", "is_pinned", "body", "updated_at"])
        message.reactions.all().delete()
        return Response(chat_payload(course, request.user))


class CourseChatReactionView(APIView):
    def post(self, request, pk):
        message = get_object_or_404(CourseChatMessage, pk=pk)
        course = load_course(request, message.course_id, start=True)
        emoji = request.data.get("emoji")
        if emoji not in CHAT_REACTIONS:
            raise ValidationError({"emoji": "Choose one of the available reactions."})
        if message.is_deleted:
            raise ValidationError({"detail": "This message was deleted."})
        existing = CourseChatReaction.objects.filter(message=message, user=request.user, emoji=emoji)
        if existing.exists():
            existing.delete()
        else:
            try:
                CourseChatReaction.objects.create(message=message, user=request.user, emoji=emoji)
            except IntegrityError:
                pass
        return Response(chat_payload(course, request.user))


# --------------------------------------------------------------------------- online tests


def attempt_deadline(attempt):
    test = attempt.test
    return min(attempt.started_at + timedelta(minutes=test.duration_minutes), test.closes_at)


def score_answers(test, answers):
    return sum(
        int(question["marks"]) for question in test.questions or []
        if answers.get(question["id"]) == question["answer"]
    )


def finalize_attempt(attempt, answers=None, now=None):
    now = now or timezone.now()
    if answers is not None:
        attempt.answers = answers
    attempt.score = score_answers(attempt.test, attempt.answers or {})
    attempt.max_score = attempt.test.total_marks
    attempt.submitted_at = min(now, attempt_deadline(attempt))
    attempt.save(update_fields=["answers", "score", "max_score", "submitted_at"])
    return attempt


def finalize_if_expired(attempt, now=None):
    now = now or timezone.now()
    if attempt and not attempt.submitted_at and now > attempt_deadline(attempt) + TEST_SUBMIT_GRACE:
        finalize_attempt(attempt, now=now)
    return attempt


def clean_answers(test, raw):
    if raw in (None, ""):
        return {}
    if not isinstance(raw, dict):
        raise ValidationError({"answers": "Answers must map each question to an option."})
    questions = {question["id"]: question for question in test.questions or []}
    cleaned = {}
    for question_id, value in raw.items():
        if question_id not in questions:
            raise ValidationError({"answers": "An answer refers to a question that is not in this test."})
        if value is None:
            continue
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < len(questions[question_id]["options"]):
            raise ValidationError({"answers": "Choose one of the listed options for every answer."})
        cleaned[question_id] = value
    return cleaned


def test_state(test, now):
    if now < test.opens_at:
        return "upcoming"
    if now > test.closes_at:
        return "closed"
    return "open"


def student_test_payload(test, attempt, now=None):
    now = now or timezone.now()
    finalize_if_expired(attempt, now)
    payload = {
        "id": test.id,
        "module": test.module_id,
        "is_required": test.is_required,
        "title": test.title,
        "test_type": test.test_type,
        "topic": test.topic,
        "instructions": test.instructions,
        "opens_at": test.opens_at,
        "closes_at": test.closes_at,
        "duration_minutes": test.duration_minutes,
        "total_marks": test.total_marks,
        "question_count": len(test.questions or []),
        "state": test_state(test, now),
        "attempt": None,
    }
    if not attempt:
        return payload
    submitted = bool(attempt.submitted_at)
    payload["attempt"] = {
        "status": "submitted" if submitted else "in_progress",
        "started_at": attempt.started_at,
        "submitted_at": attempt.submitted_at,
        "deadline": attempt_deadline(attempt),
        "score": attempt.score if submitted else None,
        "max_score": attempt.max_score if submitted else test.total_marks,
        "answers": attempt.answers or {},
    }
    if not submitted:
        payload["questions"] = [
            {"id": question["id"], "prompt": question["prompt"], "options": question["options"], "marks": question["marks"]}
            for question in test.questions or []
        ]
    elif now > test.closes_at:
        # Correct answers are revealed only after the test window closes for everyone.
        payload["review"] = [
            {
                "id": question["id"], "prompt": question["prompt"], "options": question["options"],
                "marks": question["marks"], "answer": question["answer"],
                "selected": (attempt.answers or {}).get(question["id"]),
            }
            for question in test.questions or []
        ]
    return payload


def lead_test_payload(test):
    data = CourseTestSerializer(test).data
    attempts = list(test.attempts.all())
    submitted = [attempt for attempt in attempts if attempt.submitted_at]
    data["attempt_count"] = len(attempts)
    data["submitted_count"] = len(submitted)
    data["average_percent"] = (
        round(100 * sum(a.score or 0 for a in submitted) / sum(a.max_score or 1 for a in submitted))
        if submitted and sum(a.max_score for a in submitted) else None
    )
    return data


class CourseTestListView(APIView):
    def get(self, request, pk):
        course = load_course(request, pk, start=True)
        if is_lead(request.user):
            tests = course.tests.prefetch_related("attempts")
            for test in tests:
                for attempt in test.attempts.all():
                    finalize_if_expired(attempt)
            return Response([lead_test_payload(test) for test in tests])
        tests = list(course.tests.filter(is_published=True))
        attempts = {
            attempt.test_id: attempt
            for attempt in CourseTestAttempt.objects.filter(test__in=tests, student=request.user).select_related("test")
        }
        now = timezone.now()
        return Response([student_test_payload(test, attempts.get(test.id), now) for test in tests])

    def post(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        serializer = CourseTestSerializer(data=request.data, context={"course": course})
        serializer.is_valid(raise_exception=True)
        test = serializer.save(course=course, created_by=request.user)
        recalculate_modules(course, [test.module_id])
        return Response(lead_test_payload(test), status=status.HTTP_201_CREATED)


class CourseTestDetailView(APIView):
    def get(self, request, pk):
        test = get_object_or_404(CourseTest.objects.select_related("course"), pk=pk)
        load_course(request, test.course_id, start=True)
        if is_lead(request.user):
            return Response(lead_test_payload(test))
        if not test.is_published:
            raise Http404
        attempt = CourseTestAttempt.objects.filter(test=test, student=request.user).first()
        return Response(student_test_payload(test, attempt))

    def patch(self, request, pk):
        require_lead(request.user)
        test = get_object_or_404(CourseTest.objects.select_related("course"), pk=pk)
        previous_module = test.module_id
        serializer = CourseTestSerializer(test, data=request.data, partial=True, context={"course": test.course})
        serializer.is_valid(raise_exception=True)
        if "questions" in serializer.validated_data and test.attempts.exists():
            if serializer.validated_data["questions"] != test.questions:
                raise ValidationError({
                    "questions": "Questions cannot be changed after students have started this test."
                })
        test = serializer.save()
        recalculate_modules(test.course, [previous_module, test.module_id])
        return Response(lead_test_payload(test))

    def delete(self, request, pk):
        require_lead(request.user)
        test = get_object_or_404(CourseTest.objects.select_related("course"), pk=pk)
        course, module_id = test.course, test.module_id
        test.delete()
        recalculate_modules(course, [module_id])
        return Response(status=status.HTTP_204_NO_CONTENT)


def student_attempt_test(request, pk):
    require_student(request.user)
    test = get_object_or_404(CourseTest.objects.select_related("course"), pk=pk, is_published=True)
    load_course(request, test.course_id, start=True)
    return test


class CourseTestStartView(APIView):
    def post(self, request, pk):
        test = student_attempt_test(request, pk)
        now = timezone.now()
        attempt = CourseTestAttempt.objects.filter(test=test, student=request.user).first()
        if attempt:
            return Response(student_test_payload(test, attempt, now))
        if not test.is_open(now):
            raise ValidationError({"detail": "This test is not open right now."})
        if not test.questions:
            raise ValidationError({"detail": "This test has no questions yet."})
        try:
            attempt = CourseTestAttempt.objects.create(
                test=test, student=request.user, started_at=now, max_score=test.total_marks
            )
        except IntegrityError:
            attempt = CourseTestAttempt.objects.get(test=test, student=request.user)
        return Response(student_test_payload(test, attempt, now), status=status.HTTP_201_CREATED)


class CourseTestAttemptView(APIView):
    """Autosaves answers while the attempt is running."""

    def patch(self, request, pk):
        test = student_attempt_test(request, pk)
        attempt = get_object_or_404(CourseTestAttempt, test=test, student=request.user)
        now = timezone.now()
        if attempt.submitted_at:
            raise ValidationError({"detail": "This test has already been submitted."})
        if now > attempt_deadline(attempt) + TEST_SUBMIT_GRACE:
            finalize_attempt(attempt, now=now)
            raise ValidationError({"detail": "Time is up. Your saved answers were submitted."})
        attempt.answers = clean_answers(test, request.data.get("answers"))
        attempt.save(update_fields=["answers"])
        return Response({"saved_at": now, "answers": attempt.answers})


class CourseTestSubmitView(APIView):
    def post(self, request, pk):
        test = student_attempt_test(request, pk)
        with transaction.atomic():
            attempt = get_object_or_404(
                CourseTestAttempt.objects.select_for_update(), test=test, student=request.user
            )
            if attempt.submitted_at:
                raise ValidationError({"detail": "This test has already been submitted."})
            now = timezone.now()
            if now <= attempt_deadline(attempt) + TEST_SUBMIT_GRACE:
                answers = clean_answers(test, request.data.get("answers", attempt.answers))
                finalize_attempt(attempt, answers=answers, now=now)
            else:
                finalize_attempt(attempt, now=now)
        attempt.refresh_from_db()
        if test.module_id:
            recalculate(test.course, [request.user.id], [test.module_id])
        return Response(student_test_payload(test, attempt))


class CourseTestResultsView(APIView):
    def get(self, request, pk):
        test = get_object_or_404(CourseTest.objects.select_related("course"), pk=pk)
        require_course_manager(request.user, test.course)
        attempts = list(test.attempts.select_related("student", "test").order_by("student__full_name"))
        for attempt in attempts:
            finalize_if_expired(attempt)
        submitted = [attempt for attempt in attempts if attempt.submitted_at]
        question_stats = []
        for question in test.questions or []:
            answered = [a for a in submitted if question["id"] in (a.answers or {})]
            correct = [a for a in answered if a.answers[question["id"]] == question["answer"]]
            question_stats.append({
                "id": question["id"], "prompt": question["prompt"],
                "answered": len(answered), "correct": len(correct),
            })
        scores = [round(100 * (a.score or 0) / a.max_score) for a in submitted if a.max_score]
        return Response({
            "test": lead_test_payload(test),
            "attempts": [
                {
                    "student": learner_payload(attempt.student),
                    "status": "submitted" if attempt.submitted_at else "in_progress",
                    "started_at": attempt.started_at,
                    "submitted_at": attempt.submitted_at,
                    "score": attempt.score,
                    "max_score": attempt.max_score or test.total_marks,
                }
                for attempt in attempts
            ],
            "summary": {
                "assigned": learner_queryset(test.course).count(),
                "submitted": len(submitted),
                "average_percent": round(sum(scores) / len(scores)) if scores else None,
                "highest_percent": max(scores) if scores else None,
                "lowest_percent": min(scores) if scores else None,
            },
            "questions": question_stats,
        })


# --------------------------------------------------------------------------- weekly tasks


def task_file_payload(item):
    return {
        "id": item.id,
        "name": item.original_name,
        "content_type": item.content_type,
        "size": item.file_size,
        "kind": "video" if item.content_type.startswith("video/") else "image",
        "download_url": "/api/course-task-files/{}/download/".format(item.id),
        "preview_url": "/api/course-task-files/{}/download/?inline=1".format(item.id),
    }


def submission_payload(submission, include_student=False):
    data = {
        "id": submission.id,
        "task": submission.task_id,
        "link": submission.link,
        "notes": submission.notes,
        "status": submission.status,
        "is_late": submission.is_late,
        "score": submission.score,
        "feedback": submission.feedback,
        "evaluated_at": submission.evaluated_at,
        "evaluated_by_name": submission.evaluated_by.full_name if submission.evaluated_by_id else "",
        "submitted_at": submission.submitted_at,
        "files": [task_file_payload(item) for item in submission.files.all()],
    }
    if include_student:
        data["student"] = learner_payload(submission.student)
    return data


def task_state(task, submission, now):
    if submission and submission.status == CourseTaskSubmission.Status.APPROVED:
        return "approved"
    if submission and submission.status == CourseTaskSubmission.Status.NEEDS_CHANGES:
        return "needs_changes"
    if now <= task.due_at:
        return "submitted" if submission else "open"
    if submission:
        return "submitted"
    return "late_allowed" if task.allow_late else "closed"


class CourseTaskListView(APIView):
    def get(self, request, pk):
        course = load_course(request, pk, start=True)
        now = timezone.now()
        if is_lead(request.user):
            tasks = course.tasks.annotate(
                submission_count=Count("submissions"),
                pending_count=Count("submissions", filter=Q(submissions__status=CourseTaskSubmission.Status.SUBMITTED)),
                approved_count=Count("submissions", filter=Q(submissions__status=CourseTaskSubmission.Status.APPROVED)),
            )
            rows = []
            for task in tasks:
                data = CourseTaskSerializer(task).data
                data.update({
                    "submission_count": task.submission_count,
                    "pending_count": task.pending_count,
                    "approved_count": task.approved_count,
                })
                rows.append(data)
            return Response(rows)
        tasks = list(course.tasks.filter(is_published=True))
        submissions = {
            submission.task_id: submission
            for submission in CourseTaskSubmission.objects.filter(
                task__in=tasks, student=request.user
            ).select_related("evaluated_by").prefetch_related("files")
        }
        rows = []
        for task in tasks:
            data = CourseTaskSerializer(task).data
            submission = submissions.get(task.id)
            data["state"] = task_state(task, submission, now)
            data["submission"] = submission_payload(submission) if submission else None
            rows.append(data)
        return Response(rows)

    def post(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        serializer = CourseTaskSerializer(data=request.data, context={"course": course})
        serializer.is_valid(raise_exception=True)
        task = serializer.save(course=course, created_by=request.user)
        recalculate_modules(course, [task.module_id])
        return Response(CourseTaskSerializer(task).data, status=status.HTTP_201_CREATED)


class CourseTaskDetailView(APIView):
    def patch(self, request, pk):
        require_lead(request.user)
        task = get_object_or_404(CourseTask.objects.select_related("course"), pk=pk)
        previous_module = task.module_id
        serializer = CourseTaskSerializer(task, data=request.data, partial=True, context={"course": task.course})
        serializer.is_valid(raise_exception=True)
        task = serializer.save()
        recalculate_modules(task.course, [previous_module, task.module_id])
        return Response(CourseTaskSerializer(task).data)

    def delete(self, request, pk):
        require_lead(request.user)
        task = get_object_or_404(CourseTask.objects.select_related("course"), pk=pk)
        course, module_id = task.course, task.module_id
        files = [item.file for item in CourseTaskFile.objects.filter(submission__task=task)]
        task.delete()
        for field in files:
            delete_stored_file(field)
        recalculate_modules(course, [module_id])
        return Response(status=status.HTTP_204_NO_CONTENT)


class CourseTaskSubmitView(APIView):
    """Creates or updates the student's submission (files, link, notes) in one request."""

    def post(self, request, pk):
        require_student(request.user)
        task = get_object_or_404(CourseTask.objects.select_related("course"), pk=pk, is_published=True)
        load_course(request, task.course_id, start=True)
        now = timezone.now()
        submission = CourseTaskSubmission.objects.filter(task=task, student=request.user).first()
        if submission and submission.status == CourseTaskSubmission.Status.APPROVED:
            raise ValidationError({"detail": "This task is already approved and can no longer be changed."})
        reopened = submission and submission.status == CourseTaskSubmission.Status.NEEDS_CHANGES
        if now > task.due_at and not (task.allow_late or reopened):
            raise ValidationError({"detail": "The deadline for this task has passed."})

        link = str(request.data.get("link") or "").strip()
        notes = str(request.data.get("notes") or "").strip()
        if len(notes) > 3000:
            raise ValidationError({"notes": "Notes can be at most 3000 characters."})
        if link:
            if not task.accepts_links:
                raise ValidationError({"link": "This task does not accept links."})
            from django.core.exceptions import ValidationError as DjangoValidationError
            from django.core.validators import URLValidator
            try:
                URLValidator(schemes=["http", "https"])(link)
            except DjangoValidationError:
                raise ValidationError({"link": "Enter a full link starting with http:// or https://."})

        if hasattr(request.data, "getlist"):
            remove_ids = request.data.getlist("remove_file_ids")
        else:
            remove_ids = request.data.get("remove_file_ids") or []
            if not isinstance(remove_ids, list):
                remove_ids = [remove_ids]
        try:
            remove_ids = {int(value) for value in remove_ids if str(value).strip()}
        except (TypeError, ValueError):
            raise ValidationError({"remove_file_ids": "Invalid file selection."})

        allowed = {}
        if task.accepts_images:
            allowed.update({extension: (content_type, IMAGE_LIMIT) for extension, content_type in IMAGE_TYPES.items()})
        if task.accepts_videos:
            allowed.update({extension: (content_type, VIDEO_LIMIT) for extension, content_type in VIDEO_TYPES.items()})
        uploads = request.FILES.getlist("files")
        validated = []
        for uploaded in uploads:
            extension = os.path.splitext(uploaded.name or "")[1].lower()
            if extension not in allowed:
                accepted = " and ".join(
                    label for label, enabled in (("screenshots", task.accepts_images), ("videos", task.accepts_videos)) if enabled
                ) or "no files"
                raise ValidationError({"files": "{} is not accepted. This task accepts {}.".format(uploaded.name, accepted)})
            content_type, limit = allowed[extension]
            validate_upload(uploaded, {extension: content_type}, limit, "files")
            validated.append((uploaded, content_type))

        kept_files = list(submission.files.exclude(pk__in=remove_ids)) if submission else []
        if len(kept_files) + len(validated) > task.max_files:
            raise ValidationError({"files": "Upload at most {} file{}.".format(task.max_files, "" if task.max_files == 1 else "s")})
        if not link and not kept_files and not validated:
            raise ValidationError({"detail": "Add a screenshot, a video, or a link before submitting."})

        removed_fields = []
        with transaction.atomic():
            if submission is None:
                submission = CourseTaskSubmission(task=task, student=request.user)
            submission.link = link
            submission.notes = notes
            submission.status = CourseTaskSubmission.Status.SUBMITTED
            submission.is_late = now > task.due_at
            submission.score = None
            submission.evaluated_at = None
            submission.submitted_at = now
            submission.save()
            for item in submission.files.filter(pk__in=remove_ids):
                removed_fields.append(item.file)
                item.delete()
            for uploaded, content_type in validated:
                item = CourseTaskFile(
                    submission=submission, original_name=os.path.basename(uploaded.name)[:255],
                    content_type=content_type, file_size=uploaded.size,
                )
                item.file.save(os.path.basename(uploaded.name), uploaded, save=False)
                item.save()
        for field in removed_fields:
            delete_stored_file(field)
        if task.module_id:
            recalculate(task.course, [request.user.id], [task.module_id])
        submission = CourseTaskSubmission.objects.select_related("evaluated_by").prefetch_related("files").get(pk=submission.pk)
        return Response(submission_payload(submission), status=status.HTTP_201_CREATED)


class CourseTaskSubmissionListView(APIView):
    def get(self, request, pk):
        task = get_object_or_404(CourseTask.objects.select_related("course"), pk=pk)
        require_course_manager(request.user, task.course)
        submissions = list(task.submissions.select_related("student", "evaluated_by").prefetch_related("files"))
        submitted_ids = {submission.student_id for submission in submissions}
        missing = [learner_payload(student) for student in learner_queryset(task.course) if student.id not in submitted_ids]
        return Response({
            "task": CourseTaskSerializer(task).data,
            "submissions": [submission_payload(submission, include_student=True) for submission in submissions],
            "missing": missing,
        })


class CourseTaskReviewView(APIView):
    def patch(self, request, pk):
        submission = get_object_or_404(CourseTaskSubmission.objects.select_related("task__course"), pk=pk)
        require_course_manager(request.user, submission.task.course)
        serializer = CourseTaskReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        score = data.get("score")
        if score is not None and score > submission.task.max_score:
            raise ValidationError({"score": "Score cannot be more than {}.".format(submission.task.max_score)})
        if data["status"] == CourseTaskSubmission.Status.APPROVED and score is None:
            raise ValidationError({"score": "Enter a score to approve this submission."})
        submission.status = data["status"]
        submission.score = score
        submission.feedback = data.get("feedback", "").strip()
        submission.evaluated_by = request.user
        submission.evaluated_at = timezone.now()
        submission.save(update_fields=["status", "score", "feedback", "evaluated_by", "evaluated_at", "updated_at"])
        if submission.task.module_id:
            recalculate(submission.task.course, [submission.student_id], [submission.task.module_id])
        submission = CourseTaskSubmission.objects.select_related("student", "evaluated_by").prefetch_related("files").get(pk=pk)
        return Response(submission_payload(submission, include_student=True))


class CourseTaskFileDownloadView(APIView):
    def get(self, request, pk):
        item = get_object_or_404(CourseTaskFile.objects.select_related("submission__task__course"), pk=pk)
        submission = item.submission
        if is_lead(request.user):
            require_course_manager(request.user, submission.task.course)
        else:
            if submission.student_id != request.user.id:
                raise Http404
            load_course(request, submission.task.course_id)
        inline = request.query_params.get("inline") == "1"
        return private_file_response(item.file, item.original_name, item.content_type, inline=inline)


# --------------------------------------------------------------------------- progress


def compute_progress(course, students, now=None):
    """Progress figures for each student: curriculum, tests, tasks and overall completion."""
    now = now or timezone.now()
    student_ids = [student.id for student in students]
    module_ids = list(course.modules.values_list("id", flat=True))
    tests = list(course.tests.filter(is_published=True, opens_at__lte=now))
    tasks = list(course.tasks.filter(is_published=True))

    # Only verified completions count: every required activity of the module is satisfied.
    completions = {}
    for (module_id, student_id), result in recalculate(course, student_ids, now=now).items():
        if result["status"] == "completed":
            completions.setdefault(student_id, set()).add(module_id)

    attempts = {}
    for attempt in CourseTestAttempt.objects.filter(test__in=tests, student_id__in=student_ids).select_related("test"):
        finalize_if_expired(attempt, now)
        attempts.setdefault(attempt.student_id, {})[attempt.test_id] = attempt

    submissions = {}
    for submission in CourseTaskSubmission.objects.filter(task__in=tasks, student_id__in=student_ids):
        submissions.setdefault(submission.student_id, {})[submission.task_id] = submission

    enrollments = {e.user_id: e for e in Enrollment.objects.filter(course=course, user_id__in=student_ids)}
    feedback_ids = set(CourseFeedback.objects.filter(course=course, student_id__in=student_ids).values_list("student_id", flat=True))
    # Responses to the course's dynamic feedback form count as well as the older fixed form.
    feedback_ids |= set(HackathonFeedbackResponse.objects.filter(
        form__course=course, student_id__in=student_ids
    ).values_list("student_id", flat=True))
    certificates = {}
    for certificate in Certificate.objects.filter(course=course, recipient_id__in=student_ids).exclude(
        status=Certificate.Status.REVOKED
    ):
        certificates[certificate.recipient_id] = certificate

    results = {}
    for student in students:
        done_modules = completions.get(student.id, set())
        student_attempts = attempts.get(student.id, {})
        submitted_tests = [a for a in student_attempts.values() if a.submitted_at]
        student_submissions = submissions.get(student.id, {})
        evaluated = [s for s in student_submissions.values() if s.score is not None]
        tasks_by_id = {task.id: task for task in tasks}

        test_max = sum(a.max_score for a in submitted_tests)
        test_percent = round(100 * sum(a.score or 0 for a in submitted_tests) / test_max) if test_max else None
        task_max = sum(tasks_by_id[s.task_id].max_score for s in evaluated)
        task_percent = round(100 * sum(s.score for s in evaluated) / task_max) if task_max else None
        percents = [value for value in (test_percent, task_percent) if value is not None]

        total_items = len(module_ids) + len(tests) + len(tasks)
        done_items = len(done_modules) + len(submitted_tests) + len(student_submissions)
        enrollment = enrollments.get(student.id)
        certificate = certificates.get(student.id)
        results[student.id] = {
            "student": learner_payload(student),
            "enrollment_id": enrollment.id if enrollment else None,
            "status": enrollment.status if enrollment else "not_started",
            "started_at": enrollment.created_at if enrollment else None,
            "modules_completed": len(done_modules),
            "modules_total": len(module_ids),
            "tests_submitted": len(submitted_tests),
            "tests_total": len(tests),
            "test_percent": test_percent,
            "tasks_submitted": len(student_submissions),
            "tasks_approved": sum(1 for s in student_submissions.values() if s.status == CourseTaskSubmission.Status.APPROVED),
            "tasks_total": len(tasks),
            "task_percent": task_percent,
            "performance_percent": round(sum(percents) / len(percents)) if percents else None,
            "completion_percent": round(100 * done_items / total_items) if total_items else 0,
            "feedback_submitted": student.id in feedback_ids,
            "certificate": {
                "id": certificate.id, "status": certificate.status, "certificate_id": certificate.certificate_id,
            } if certificate else None,
        }
    return results, tests, tasks


class CourseProgressView(APIView):
    def get(self, request, pk):
        course = load_course(request, pk, start=True)
        now = timezone.now()
        if is_lead(request.user):
            require_course_manager(request.user, course)
            learners = list(learner_queryset(course))
            progress, _, _ = compute_progress(course, learners, now)
            rows = [progress[learner.id] for learner in learners]
            completion = [row["completion_percent"] for row in rows]
            performance = [row["performance_percent"] for row in rows if row["performance_percent"] is not None]
            return Response({
                "summary": {
                    "learners": len(rows),
                    "started": sum(1 for row in rows if row["status"] != "not_started"),
                    "completed": sum(1 for row in rows if row["status"] == Enrollment.Status.COMPLETED),
                    "average_completion": round(sum(completion) / len(completion)) if completion else 0,
                    "average_performance": round(sum(performance) / len(performance)) if performance else None,
                },
                "learners": rows,
            })
        progress, tests, tasks = compute_progress(course, [request.user], now)
        row = progress[request.user.id]
        attempts = {a.test_id: a for a in CourseTestAttempt.objects.filter(test__in=tests, student=request.user)}
        submissions = {s.task_id: s for s in CourseTaskSubmission.objects.filter(task__in=tasks, student=request.user)}
        completed = set(CourseModuleCompletion.objects.filter(
            module__course=course, student=request.user, verified_at__isnull=False
        ).values_list("module_id", flat=True))
        row["modules"] = [
            {"id": module.id, "title": module.title, "completed": module.id in completed}
            for module in course.modules.all()
        ]
        row["tests"] = [
            {
                "id": test.id, "title": test.title, "test_type": test.test_type,
                "closes_at": test.closes_at,
                "submitted": bool(attempts.get(test.id) and attempts[test.id].submitted_at),
                "score": attempts[test.id].score if attempts.get(test.id) and attempts[test.id].submitted_at else None,
                "max_score": test.total_marks,
            }
            for test in tests
        ]
        row["tasks"] = [
            {
                "id": task.id, "title": task.title, "week_number": task.week_number, "due_at": task.due_at,
                "status": submissions[task.id].status if task.id in submissions else "not_submitted",
                "score": submissions[task.id].score if task.id in submissions else None,
                "max_score": task.max_score,
            }
            for task in tasks
        ]
        return Response(row)


def tracking_row(student, module, result, enrollment):
    items = result["items"] if result else []
    touched = [item for item in items if item["status"] not in ("not_started", "not_open", "missed")]
    return {
        "student": learner_payload(student),
        "module": {"id": module.id, "title": module.title},
        "enrollment_status": enrollment.status if enrollment else "not_started",
        "module_status": result["status"] if result else "no_activities",
        "required_total": result["required_total"] if result else 0,
        "completed_count": result["completed_count"] if result else 0,
        "pending_count": result["pending_count"] if result else 0,
        "task_total": result["task_total"] if result else 0,
        "test_total": result["test_total"] if result else 0,
        "under_review": result["under_review"] if result else 0,
        "revision_required": sum(1 for item in items if item["status"] == "revision_required"),
        "missed": sum(1 for item in items if item["status"] == "missed"),
        "has_submissions": bool(touched),
        "completed_at": result["completed_at"] if result else None,
        "last_activity": result["last_activity"] if result else None,
    }


class CourseSubmissionTrackingView(APIView):
    """Lead view: every assigned learner's progress in one module, plus per-module summaries.

    ``?module=<id>`` picks the module; without it the first module that has required activities
    (or simply the first module) is shown.
    """

    def get(self, request, pk):
        course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
        require_course_manager(request.user, course)
        now = timezone.now()
        modules = list(course.modules.all())
        learners = list(learner_queryset(course))
        results = recalculate(course, [learner.id for learner in learners], now=now)
        enrollments = {e.user_id: e for e in Enrollment.objects.filter(course=course, user__in=learners)}

        summaries = []
        for index, module in enumerate(modules, start=1):
            rows = [results.get((module.id, learner.id)) for learner in learners]
            rows = [row for row in rows if row]
            first = rows[0] if rows else None
            counts = {key: sum(1 for row in rows if row["status"] == key) for key in (
                "not_started", "in_progress", "submission_pending", "completed")}
            summaries.append({
                "id": module.id, "title": module.title, "position": index,
                "required_total": first["required_total"] if first else (
                    course.tasks.filter(module=module, is_published=True, is_required=True).count()
                    + course.tests.filter(module=module, is_published=True, is_required=True).count()
                ),
                "task_total": first["task_total"] if first else 0,
                "test_total": first["test_total"] if first else 0,
                "learners": len(learners),
                "under_review": sum(row["under_review"] for row in rows),
                **counts,
            })

        selected = None
        wanted = request.query_params.get("module")
        if wanted:
            try:
                selected = next(module for module in modules if module.id == int(wanted))
            except (StopIteration, ValueError):
                raise ValidationError({"module": "Choose a module from this course."})
        elif modules:
            selected = next(
                (module for module, summary in zip(modules, summaries) if summary["required_total"]), modules[0]
            )

        rows = [
            tracking_row(learner, selected, results.get((selected.id, learner.id)), enrollments.get(learner.id))
            for learner in learners
        ] if selected else []
        return Response({
            "course": {"id": course.id, "title": course.title},
            "modules": summaries,
            "module": selected.id if selected else None,
            "summary": {
                "learners": len(learners),
                "started": sum(1 for learner in learners if learner.id in enrollments),
                "modules": len(modules),
                "modules_with_activities": sum(1 for summary in summaries if summary["required_total"]),
                "modules_completed": sum(summary["completed"] for summary in summaries),
                "under_review": sum(summary["under_review"] for summary in summaries),
            },
            "rows": rows,
        })


def test_attempt_record(test, attempt):
    if not attempt:
        return None
    submitted = bool(attempt.submitted_at)
    return {
        "status": "submitted" if submitted else "in_progress",
        "started_at": attempt.started_at,
        "submitted_at": attempt.submitted_at,
        "score": attempt.score if submitted else None,
        "max_score": attempt.max_score or test.total_marks,
        "answered": len(attempt.answers or {}),
        "question_count": len(test.questions or []),
    }


class CourseLearnerRecordView(APIView):
    """Lead view of one learner: every module, its required activities, submissions (with files),
    test attempts, scores and feedback. Reviews go through the existing review endpoint."""

    def get(self, request, pk, user_id):
        course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
        require_course_manager(request.user, course)
        student = learner_queryset(course).filter(pk=user_id).first()
        if student is None:
            # Former learners (branch or year changed) keep their record if they left work behind.
            student = get_object_or_404(
                User.objects.filter(role=User.Role.STUDENT).filter(
                    Q(course_task_submissions__task__course=course)
                    | Q(course_test_attempts__test__course=course)
                    | Q(enrollment__course=course)
                ).distinct(),
                pk=user_id,
            )
        now = timezone.now()
        results = recalculate(course, [student.id], now=now)
        tasks = list(course.tasks.filter(is_published=True))
        tests = list(course.tests.filter(is_published=True))
        submissions = {
            item.task_id: item for item in CourseTaskSubmission.objects.filter(
                task__in=tasks, student=student
            ).select_related("evaluated_by", "student").prefetch_related("files")
        }
        attempts = {}
        for attempt in CourseTestAttempt.objects.filter(test__in=tests, student=student).select_related("test"):
            finalize_if_expired(attempt, now)
            attempts[attempt.test_id] = attempt

        def task_record(task):
            submission = submissions.get(task.id)
            data = CourseTaskSerializer(task).data
            data["state"] = task_state(task, submission, now)
            data["submission"] = submission_payload(submission, include_student=True) if submission else None
            return data

        def test_record(test):
            return {
                "id": test.id, "title": test.title, "test_type": test.test_type, "module": test.module_id,
                "is_required": test.is_required, "opens_at": test.opens_at, "closes_at": test.closes_at,
                "total_marks": test.total_marks, "state": test_state(test, now),
                "attempt": test_attempt_record(test, attempts.get(test.id)),
            }

        modules = []
        for index, module in enumerate(course.modules.all(), start=1):
            result = results.get((module.id, student.id))
            modules.append({
                "id": module.id, "title": module.title, "position": index,
                "progress": module_progress_payload(result) if result else None,
                "tasks": [task_record(task) for task in tasks if task.module_id == module.id],
                "tests": [test_record(test) for test in tests if test.module_id == module.id],
            })
        enrollment = Enrollment.objects.filter(course=course, user=student).first()
        return Response({
            "student": learner_payload(student),
            "enrollment_status": enrollment.status if enrollment else "not_started",
            "started_at": enrollment.created_at if enrollment else None,
            "modules": modules,
            "course_tasks": [task_record(task) for task in tasks if task.module_id is None],
            "course_tests": [test_record(test) for test in tests if test.module_id is None],
        })


class CourseLearnerStatusView(APIView):
    def patch(self, request, pk, user_id):
        require_lead(request.user)
        course = get_object_or_404(Course, pk=pk)
        student = get_object_or_404(learner_queryset(course), pk=user_id)
        value = request.data.get("status")
        if value not in (Enrollment.Status.ONGOING, Enrollment.Status.COMPLETED):
            raise ValidationError({"status": "Choose ongoing or completed."})
        enrollment, _ = Enrollment.objects.get_or_create(user=student, course=course)
        enrollment.status = value
        enrollment.save(update_fields=["status"])
        return Response({"enrollment_id": enrollment.id, "status": enrollment.status})


# --------------------------------------------------------------------------- feedback


def feedback_entry_payload(entry, lead_view=False):
    data = CourseFeedbackSerializer(entry).data
    if lead_view:
        data["student"] = None if entry.is_anonymous else {
            "id": entry.student.id, "full_name": entry.student.full_name,
            "branch": entry.student.branch, "year_of_study": entry.student.year_of_study,
        }
    return data


class CourseFeedbackView(APIView):
    def get(self, request, pk):
        course = load_course(request, pk, start=True)
        if is_lead(request.user):
            entries = list(course.feedback_entries.select_related("student"))
            count = len(entries)
            distribution = {str(value): sum(1 for e in entries if e.rating == value) for value in range(1, 6)}
            pace = {choice: sum(1 for e in entries if e.pace == choice) for choice, _ in CourseFeedback.Pace.choices}
            return Response({
                "summary": {
                    "responses": count,
                    "learners": learner_queryset(course).count(),
                    "average_rating": round(sum(e.rating for e in entries) / count, 1) if count else None,
                    "average_instructor_rating": round(sum(e.instructor_rating for e in entries) / count, 1) if count else None,
                    "recommend_percent": round(100 * sum(1 for e in entries if e.would_recommend) / count) if count else None,
                    "distribution": distribution,
                    "pace": pace,
                },
                "entries": [feedback_entry_payload(entry, lead_view=True) for entry in entries],
            })
        entry = CourseFeedback.objects.filter(course=course, student=request.user).first()
        return Response({"feedback": CourseFeedbackSerializer(entry).data if entry else None})

    def post(self, request, pk):
        require_student(request.user)
        course = load_course(request, pk, start=True)
        entry = CourseFeedback.objects.filter(course=course, student=request.user).first()
        serializer = CourseFeedbackSerializer(entry, data=request.data)
        serializer.is_valid(raise_exception=True)
        entry = serializer.save(course=course, student=request.user)
        return Response({"feedback": CourseFeedbackSerializer(entry).data}, status=status.HTTP_201_CREATED)


# --------------------------------------------------------------------------- certificates


def course_certificate_payload(certificate):
    return {
        "id": certificate.id,
        "certificate_id": certificate.certificate_id,
        "recipient": certificate.recipient_id,
        "recipient_name": certificate.recipient_name,
        "registration_number": certificate.registration_number,
        "department": certificate.department,
        "title": certificate.title,
        "event_name": certificate.event_name,
        "status": certificate.status,
        "issue_date": certificate.issue_date,
        "completion_date": certificate.completion_date,
        "published_at": certificate.published_at,
        "revoked_at": certificate.revoked_at,
        "revoked_reason": certificate.revoked_reason,
        "download_url": "/api/course-certificates/{}/download/".format(certificate.id),
        "verify_url": "/api/certificates/verify/{}/".format(certificate.certificate_id),
    }


def new_certificate_id():
    while True:
        candidate = "SLTC-{}-{}".format(timezone.now().strftime("%Y%m"), secrets.token_hex(5).upper())
        if not Certificate.objects.filter(certificate_id=candidate).exists():
            return candidate


def course_mode(course):
    modes = set(course.class_slots.values_list("mode", flat=True))
    if modes == {CourseClassSlot.Mode.ONLINE}:
        return "Online"
    if len(modes) > 1:
        return "Hybrid"
    return "Offline"


def publish_certificate(certificate, actor):
    certificate.status = Certificate.Status.PUBLISHED
    certificate.published_at = timezone.now()
    frozen = freeze_design(certificate)
    certificate.save(update_fields=["status", "published_at", "updated_at"] + frozen)
    CertificateAudit.objects.create(
        certificate=certificate, actor=actor, action="published",
        details={"published_at": certificate.published_at.isoformat(), "source": "course", "template_version": certificate.template_version},
    )


class CourseCertificateListView(APIView):
    def get(self, request, pk):
        course = load_course(request, pk, start=True)
        certificates = Certificate.objects.filter(course=course).order_by("recipient_name")
        if is_lead(request.user):
            require_course_manager(request.user, course)
        else:
            certificates = certificates.filter(recipient=request.user, status=Certificate.Status.PUBLISHED)
        return Response([course_certificate_payload(certificate) for certificate in certificates])

    def post(self, request, pk):
        require_lead(request.user)
        course = get_object_or_404(Course.objects.select_related("instructor"), pk=pk)
        require_course_manager(request.user, course)
        user_ids = request.data.get("user_ids")
        if not isinstance(user_ids, list) or not user_ids:
            raise ValidationError({"user_ids": "Select at least one learner."})
        try:
            user_ids = {int(value) for value in user_ids}
        except (TypeError, ValueError):
            raise ValidationError({"user_ids": "Select learners from this course."})
        learners = list(learner_queryset(course).filter(pk__in=user_ids))
        if len(learners) != len(user_ids):
            raise ValidationError({"user_ids": "Certificates can only be generated for learners assigned to this course."})

        issue_date = timezone.localdate()
        if request.data.get("issue_date"):
            issue_date = parse_date(str(request.data.get("issue_date")))
            if not issue_date:
                raise ValidationError({"issue_date": "Enter a valid issue date."})
        instructor_name = course.instructor.full_name if course.instructor_id else "Course Instructor"

        def text(key, default, limit=160):
            return (str(request.data.get(key) or "").strip() or default)[:limit]

        signatory_name = text("signatory_name", instructor_name)
        signatory_designation = text("signatory_designation", "Course Instructor")
        second_name = text("second_signatory_name", "Team SLTC")
        second_designation = text("second_signatory_designation", "Student-Led Tech Community")
        achievement = str(request.data.get("achievement_statement") or "").strip()[:300]
        signatories = parse_signatories(request.data.get("signatories"), COURSE_ROLES)
        if signatories is not None:
            chosen = legacy_fields(signatories)
            signatory_name = chosen["signatory_name"]
            signatory_designation = chosen["signatory_designation"]
            second_name = chosen["second_signatory_name"]
            second_designation = chosen["second_signatory_designation"]
        publish = bool(request.data.get("publish"))
        mode = course_mode(course)
        design = design_choice(request.data, "course")

        existing = set(
            Certificate.objects.filter(course=course, recipient__in=learners)
            .exclude(status=Certificate.Status.REVOKED).values_list("recipient_id", flat=True)
        )
        created = []
        skipped = []
        with transaction.atomic():
            for learner in learners:
                if learner.id in existing:
                    skipped.append(learner.full_name)
                    continue
                certificate = Certificate.objects.create(
                    certificate_id=new_certificate_id(),
                    recipient=learner,
                    recipient_name=learner.full_name,
                    registration_number=learner.roll_number or learner.username,
                    department=learner.branch,
                    college=CERTIFICATE_COLLEGE_NAME,
                    certificate_type="Course Completion",
                    event_name=course.title,
                    event_category="Course",
                    event_description=course.short_description,
                    event_date=course.starts_on,
                    completion_date=course.ends_on or issue_date,
                    issue_date=issue_date,
                    event_mode=mode,
                    title="Certificate of Completion",
                    description="has successfully completed the course requirements",
                    achievement_statement=achievement,
                    signatory_name=signatory_name,
                    signatory_designation=signatory_designation,
                    second_signatory_name=second_name,
                    second_signatory_designation=second_designation,
                    course=course,
                    status=Certificate.Status.DRAFT,
                    **design,
                    created_by=request.user,
                )
                if signatories:
                    attach_signatories(certificate, signatories)
                CertificateAudit.objects.create(
                    certificate=certificate, actor=request.user, action="created",
                    details={"recipient_name": learner.full_name, "course_id": course.id},
                )
                if publish:
                    publish_certificate(certificate, request.user)
                enrollment, _ = Enrollment.objects.get_or_create(user=learner, course=course)
                if enrollment.status != Enrollment.Status.COMPLETED:
                    enrollment.status = Enrollment.Status.COMPLETED
                    enrollment.save(update_fields=["status"])
                created.append(certificate)
        return Response({
            "created": [course_certificate_payload(certificate) for certificate in created],
            "skipped": skipped,
        }, status=status.HTTP_201_CREATED)


class CourseCertificateDetailView(APIView):
    def patch(self, request, pk):
        certificate = managed_course_certificate(request, pk)
        requested = request.data.get("status")
        if requested == Certificate.Status.PUBLISHED:
            if certificate.status != Certificate.Status.DRAFT:
                raise ValidationError({"status": "Only draft certificates can be published."})
            publish_certificate(certificate, request.user)
        elif requested == Certificate.Status.REVOKED:
            if certificate.status != Certificate.Status.PUBLISHED:
                raise ValidationError({"status": "Only published certificates can be revoked."})
            certificate.status = Certificate.Status.REVOKED
            certificate.revoked_at = timezone.now()
            certificate.revoked_reason = str(request.data.get("revoked_reason") or "").strip()[:500]
            certificate.save(update_fields=["status", "revoked_at", "revoked_reason", "updated_at"])
            reopen_course_completion(certificate)
            CertificateAudit.objects.create(
                certificate=certificate, actor=request.user, action="revoked",
                details={"reason": certificate.revoked_reason, "source": "course"},
            )
        else:
            raise ValidationError({"status": "Choose published or revoked."})
        return Response(course_certificate_payload(certificate))

    def delete(self, request, pk):
        certificate = managed_course_certificate(request, pk)
        if certificate.status != Certificate.Status.DRAFT:
            raise ValidationError({"detail": "Only draft certificates can be deleted. Revoke a published certificate instead."})
        with transaction.atomic():
            reopen_course_completion(certificate)
            certificate.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CourseCertificateDownloadView(APIView):
    def get(self, request, pk):
        if is_lead(request.user):
            certificate = managed_course_certificate(request, pk)
        else:
            certificate = get_object_or_404(
                Certificate, pk=pk, course__isnull=False,
                recipient=request.user, status=Certificate.Status.PUBLISHED,
            )
        return certificate_file_response(certificate, request)
