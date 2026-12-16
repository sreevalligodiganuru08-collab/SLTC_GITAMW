import base64
import hashlib
import json
import mimetypes
import os
import secrets
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import FileResponse, Http404, HttpResponse
from django.core.files.base import ContentFile
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_protect
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .models import (
    Announcement,
    Bootcamp,
    BootcampFeedback,
    BootcampRegistration,
    Certificate,
    CertificateAudit,
    Course,
    Enrollment,
    Hackathon,
    HackathonDomain,
    HackathonFeedbackAnswer,
    HackathonFeedbackForm,
    HackathonFeedbackQuestion,
    HackathonFeedbackResponse,
    HackathonRegistration,
    HackathonSubmission,
    HackathonNotification,
    HackathonCertificate,
    HackathonAuditLog,
    EvaluationHistory,
    ProblemStatement,
    SubmissionFile,
    Team,
    TeamMembership,
    TeamInvitation,
    TeamPayment,
    MentoringRegistration,
    MentoringSession,
    User,
)
from .permissions import IsLead, IsLeadOrAdmin, IsStudent
from .payments import (
    GatewayUnavailable,
    create_or_reuse_order,
    process_webhook,
    reconcile_payment,
    serialize_payment,
    verify_checkout,
    initiate_full_refund,
    lead_payment_report,
)

logger = logging.getLogger(__name__)
from .serializers import (
    AnnouncementSerializer,
    BootcampRegistrationSerializer,
    BootcampFeedbackSerializer,
    BootcampSerializer,
    CourseSerializer,
    EnrollmentSerializer,
    EnrollmentUpdateSerializer,
    HackathonRegistrationCreateSerializer,
    HackathonRegistrationSerializer,
    HackathonFeedbackFormSerializer,
    HackathonFeedbackFormUpdateSerializer,
    HackathonFeedbackSubmissionSerializer,
    HackathonSerializer,
    HackathonSubmissionCreateSerializer,
    HackathonSubmissionReviewSerializer,
    HackathonSubmissionSerializer,
    HackathonNotificationSerializer,
    HackathonCertificateSerializer,
    CertificateSerializer,
    ProblemStatementSerializer,
    TeamCreateSerializer,
    TeamJoinSerializer,
    TeamSerializer,
    CertificateIssueSerializer,
    LoginSerializer,
    MentoringRegistrationSerializer,
    MentoringSessionSerializer,
    ProfileSerializer,
    PublicUserSerializer,
    RegistrationSerializer,
)

CERTIFICATE_COLLEGE_NAME = "Gounthami Institute of Technology and Management for Women ( Autonomous )"


def validate_selected_domains(hackathon, domain_ids):
    available = list(hackathon.domains.filter(is_available=True))
    if hackathon.domain_selection_mode == "single":
        if len(available) != 1:
            raise ValidationError({"detail": "This hackathon's fixed domain is not configured correctly. Please contact a lead."})
        fixed = available[0]
        if domain_ids and domain_ids != [fixed.id]:
            raise ValidationError({"selected_domain_ids": "This hackathon has a fixed domain; students cannot change it."})
        return [fixed]
    if len(available) < 2:
        raise ValidationError({"detail": "This hackathon's selectable domains are not configured correctly. Please contact a lead."})
    if len(domain_ids) != 1:
        raise ValidationError({"selected_domain_ids": "Choose exactly one domain to participate in."})
    if domain_ids[0] not in {domain.id for domain in available}:
        raise ValidationError({"selected_domain_ids": "Choose one of this hackathon's available domains."})
    return [available[next(index for index, domain in enumerate(available) if domain.id == domain_ids[0])]]


DEFAULT_FEEDBACK_QUESTIONS = [
    {
        "text": "How would you rate your overall hackathon experience?",
        "answer_type": HackathonFeedbackQuestion.AnswerType.RATING,
        "is_required": True,
    },
    {
        "text": "How was the event organization and management?",
        "answer_type": HackathonFeedbackQuestion.AnswerType.RATING,
        "is_required": True,
    },
    {
        "text": "How helpful were the mentors and coordinators?",
        "answer_type": HackathonFeedbackQuestion.AnswerType.RATING,
        "is_required": True,
    },
    {
        "text": "How would you rate the problem statements?",
        "answer_type": HackathonFeedbackQuestion.AnswerType.RATING,
        "is_required": True,
    },
    {
        "text": "What did you enjoy most about this hackathon?",
        "answer_type": HackathonFeedbackQuestion.AnswerType.LONG_ANSWER,
        "is_required": False,
    },
    {
        "text": "What challenges did you face during the hackathon?",
        "answer_type": HackathonFeedbackQuestion.AnswerType.LONG_ANSWER,
        "is_required": False,
    },
    {
        "text": "What improvements would you suggest for future hackathons?",
        "answer_type": HackathonFeedbackQuestion.AnswerType.LONG_ANSWER,
        "is_required": False,
    },
    {
        "text": "Would you participate in our future hackathons?",
        "answer_type": HackathonFeedbackQuestion.AnswerType.SINGLE_CHOICE,
        "options": ["Definitely", "Maybe", "No"],
        "is_required": True,
    },
]
FEEDBACK_EMOJI_RATINGS = ["😡", "😕", "😐", "😊", "🤩"]


def get_feedback_hackathon_for_lead(request, pk):
    hackathon = get_object_or_404(Hackathon, pk=pk)
    user = request.user
    is_admin = user.is_staff or user.is_superuser
    if user.role != User.Role.LEAD and not is_admin:
        raise PermissionDenied("Lead access is required to manage feedback.")
    if not is_admin and hackathon.created_by_id != user.id:
        raise PermissionDenied("You can only manage feedback for your own hackathons.")
    return hackathon


def get_feedback_student_registration(request, pk):
    if request.user.role != User.Role.STUDENT:
        raise PermissionDenied("Student access is required to submit hackathon feedback.")
    hackathon = get_object_or_404(Hackathon, pk=pk, is_published=True)
    registration = get_object_or_404(
        HackathonRegistration,
        hackathon=hackathon,
        user=request.user,
        payment_status=HackathonRegistration.PaymentStatus.CONFIRMED,
    )
    return hackathon, registration


def validate_feedback_answer(question, value):
    empty = value is None or value == "" or value == []
    if question.answer_type in (
        HackathonFeedbackQuestion.AnswerType.SHORT_ANSWER,
        HackathonFeedbackQuestion.AnswerType.LONG_ANSWER,
    ):
        if not isinstance(value, str):
            if empty:
                value = ""
            else:
                raise ValidationError({"detail": "Text answers must be strings."})
        value = value.strip()
        limit = 500 if question.answer_type == HackathonFeedbackQuestion.AnswerType.SHORT_ANSWER else 5000
        if len(value) > limit:
            raise ValidationError({"detail": "A text answer is too long."})
        empty = not value
    elif question.answer_type == HackathonFeedbackQuestion.AnswerType.SINGLE_CHOICE:
        if empty:
            value = None
        elif not isinstance(value, str) or value not in question.options:
            raise ValidationError({"detail": "Choose one of the listed options."})
    elif question.answer_type == HackathonFeedbackQuestion.AnswerType.MULTIPLE_CHOICE:
        if empty:
            value = []
        elif (
            not isinstance(value, list)
            or any(not isinstance(option, str) or option not in question.options for option in value)
            or len(value) != len(set(value))
        ):
            raise ValidationError({"detail": "Choose valid, non-duplicate options."})
    elif question.answer_type == HackathonFeedbackQuestion.AnswerType.RATING:
        if empty:
            value = None
        elif isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > 5:
            raise ValidationError({"detail": "Choose a rating from 1 to 5."})
    elif question.answer_type == HackathonFeedbackQuestion.AnswerType.YES_NO:
        if empty:
            value = None
        elif not isinstance(value, bool):
            raise ValidationError({"detail": "Choose Yes or No."})
    elif question.answer_type == HackathonFeedbackQuestion.AnswerType.EMOJI_RATING:
        if empty:
            value = None
        elif not isinstance(value, str) or value not in FEEDBACK_EMOJI_RATINGS:
            raise ValidationError({"detail": "Choose one of the available emoji ratings."})

    if question.is_required and (empty or value is None):
        raise ValidationError(
            {"detail": "Answer the required question: {}".format(question.text)}
        )
    return value


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"detail": "CSRF cookie set."})


@method_decorator(csrf_protect, name="dispatch")
class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {"user": PublicUserSerializer(user).data, "detail": "Account created. You can now sign in."},
            status=status.HTTP_201_CREATED,
        )


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = authenticate(
            request,
            username=data["username"].strip().lower(),
            password=data["password"],
        )
        if (
            user is None
            or user.email.lower() != data["email"].strip().lower()
            or user.role != data["role"]
        ):
            return Response(
                {"detail": "The username, email, password, or selected role is incorrect."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        login(request, user)
        return Response({"user": PublicUserSerializer(user).data})


class PasswordResetRequestView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    def post(self, request):
        email = request.data.get("email", "")
        if not isinstance(email, str) or len(email) > 254:
            raise ValidationError({"email": "Enter a valid email address."})
        UserModel = get_user_model()
        user = UserModel.objects.filter(
            email__iexact=email.strip(), is_active=True,
            role__in=[User.Role.STUDENT, User.Role.LEAD],
        ).first()
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = "{}/reset-password?uid={}&token={}".format(
                settings.FRONTEND_BASE_URL, uid, token
            )
            try:
                send_mail(
                    "Reset your SLTC Portal password",
                    "Use this link to choose a new password. If you did not request this, ignore this email.\n\n{}".format(reset_url),
                    settings.DEFAULT_FROM_EMAIL,
                    [user.email],
                    fail_silently=False,
                )
            except Exception:
                # Keep the response identical for existing and unknown accounts.
                logger.error("Password reset email delivery failed.")
        return Response({
            "detail": "If an active Student or Lead account uses that email, a password reset link will be sent.",
        })


class PasswordResetConfirmView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    def post(self, request):
        uid = request.data.get("uid", "")
        token = request.data.get("token", "")
        password = request.data.get("new_password", "")
        if not all(isinstance(value, str) for value in (uid, token, password)):
            raise ValidationError({"detail": "This password reset link is invalid or expired."})
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = get_user_model().objects.get(
                pk=user_id, is_active=True,
                role__in=[User.Role.STUDENT, User.Role.LEAD],
            )
        except (TypeError, ValueError, OverflowError, DjangoValidationError, get_user_model().DoesNotExist):
            raise ValidationError({"detail": "This password reset link is invalid or expired."})
        if not default_token_generator.check_token(user, token):
            raise ValidationError({"detail": "This password reset link is invalid or expired."})
        try:
            validate_password(password, user)
        except DjangoValidationError as exc:
            raise ValidationError({"new_password": list(exc.messages)})
        user.set_password(password)
        user.save(update_fields=["password"])
        return Response({"detail": "Your password has been reset. You can now sign in."})


class LogoutView(APIView):
    def post(self, request):
        logout(request)
        return Response({"detail": "You have been signed out."})


class CurrentUserView(APIView):
    def get(self, request):
        return Response(PublicUserSerializer(request.user).data)


class ProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = ProfileSerializer

    def get_object(self):
        return self.request.user


class LeadWriteListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None
    model = None

    def get_permissions(self):
        if self.request.method == "POST":
            return [permissions.IsAuthenticated(), IsLead()]
        return super().get_permissions()

    def get_queryset(self):
        queryset = self.model.objects.all()
        if self.request.user.role != User.Role.LEAD:
            queryset = queryset.filter(is_published=True)
        return queryset

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class LeadWriteDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None
    model = None

    def get_permissions(self):
        if self.request.method not in permissions.SAFE_METHODS:
            return [permissions.IsAuthenticated(), IsLead()]
        return super().get_permissions()

    def get_queryset(self):
        queryset = self.model.objects.all()
        if self.request.user.role != User.Role.LEAD:
            queryset = queryset.filter(is_published=True)
        return queryset


class CourseListCreateView(LeadWriteListCreateView):
    queryset = Course.objects.all()
    model = Course
    serializer_class = CourseSerializer


class CourseDetailView(LeadWriteDetailView):
    queryset = Course.objects.all()
    model = Course
    serializer_class = CourseSerializer


class CourseEnrollView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request, pk):
        course = get_object_or_404(Course, pk=pk, is_published=True)
        enrollment, created = Enrollment.objects.get_or_create(user=request.user, course=course)
        return Response(
            EnrollmentSerializer(enrollment).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class BootcampListCreateView(LeadWriteListCreateView):
    queryset = Bootcamp.objects.all()
    model = Bootcamp
    serializer_class = BootcampSerializer


class BootcampDetailView(LeadWriteDetailView):
    queryset = Bootcamp.objects.all()
    model = Bootcamp
    serializer_class = BootcampSerializer


class BootcampRegisterView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request, pk):
        bootcamp = get_object_or_404(Bootcamp, pk=pk, is_published=True)
        if not bootcamp.registration_open():
            raise ValidationError({"detail": "Registration for this bootcamp has closed."})
        existing = BootcampRegistration.objects.filter(user=request.user, bootcamp=bootcamp).first()
        if existing:
            raise ValidationError({"detail": "You are already registered for this bootcamp."})
        approved_count = BootcampRegistration.objects.filter(
            bootcamp=bootcamp,
            status=BootcampRegistration.Status.APPROVED,
        ).count()
        if bootcamp.max_participants and approved_count >= bootcamp.max_participants:
            raise ValidationError({"detail": "This bootcamp has reached participant capacity."})
        data = request.data
        department = str(data.get("department", "")).strip()
        year = str(data.get("year_of_study", "")).strip()
        if bootcamp.eligible_departments and department not in bootcamp.eligible_departments:
            raise ValidationError({"department": "Your department is not eligible for this bootcamp."})
        if bootcamp.eligible_years and year not in bootcamp.eligible_years:
            raise ValidationError({"year_of_study": "Your year of study is not eligible for this bootcamp."})
        registration, created = BootcampRegistration.objects.get_or_create(
            user=request.user,
            bootcamp=bootcamp,
            defaults={
                "student_name": str(data.get("student_name", request.user.full_name)).strip(),
                "college_id": str(data.get("college_id", "")).strip(),
                "department": department,
                "year_of_study": year,
                "phone_number": str(data.get("phone_number", "")).strip(),
            },
        )
        return Response(
            BootcampRegistrationSerializer(registration).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class BootcampRegistrationDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = BootcampRegistrationSerializer
    permission_classes = [permissions.IsAuthenticated, IsLead]
    queryset = BootcampRegistration.objects.select_related("user", "bootcamp")

    def update(self, request, *args, **kwargs):
        registration = self.get_object()
        allowed = {
            "status", "attendance_status", "participation_status",
            "remarks", "certificate_eligible",
        }
        payload = {key: request.data[key] for key in allowed if key in request.data}
        if payload.get("status") == "approved":
            capacity = registration.bootcamp.max_participants
            if capacity:
                approved_count = BootcampRegistration.objects.filter(
                    bootcamp=registration.bootcamp,
                    status=BootcampRegistration.Status.APPROVED,
                ).exclude(pk=registration.pk).count()
                if approved_count >= capacity:
                    raise ValidationError({"detail": "This bootcamp has reached participant capacity."})
        if "certificate_eligible" not in payload:
            is_present = payload.get("attendance_status", registration.attendance_status) == "present"
            has_participation = bool(payload.get("participation_status", registration.participation_status))
            payload["certificate_eligible"] = is_present and has_participation
        for key, value in payload.items():
            setattr(registration, key, value)
        registration.save()
        return Response(BootcampRegistrationSerializer(registration).data)


class BootcampFeedbackView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role == User.Role.LEAD:
            feedback = BootcampFeedback.objects.select_related("user", "bootcamp").all()
        else:
            feedback = BootcampFeedback.objects.filter(user=request.user).select_related("bootcamp")
        return Response(BootcampFeedbackSerializer(feedback, many=True).data)

    def post(self, request):
        if request.user.role != User.Role.STUDENT:
            raise permissions.PermissionDenied("Only students can submit bootcamp feedback.")
        bootcamp_id = request.data.get("bootcamp")
        bootcamp = get_object_or_404(Bootcamp, pk=bootcamp_id)
        if bootcamp.ends_at >= timezone.now():
            raise ValidationError({"detail": "Feedback can only be submitted after the bootcamp ends."})
        registration = BootcampRegistration.objects.filter(
            user=request.user,
            bootcamp=bootcamp,
            status=BootcampRegistration.Status.APPROVED,
        ).first()
        if not registration:
            raise ValidationError({"detail": "Only registered and approved participants can submit feedback."})
        if BootcampFeedback.objects.filter(user=request.user, bootcamp=bootcamp).exists():
            raise ValidationError({"detail": "Feedback has already been submitted for this bootcamp."})
        ratings = [
            int(request.data.get(key, 0))
            for key in ("overall_rating", "content_rating", "instructor_rating", "organization_rating")
        ]
        if any(rating < 1 or rating > 5 for rating in ratings):
            raise ValidationError({"detail": "All ratings must be between 1 and 5."})
        feedback = BootcampFeedback.objects.create(
            user=request.user,
            bootcamp=bootcamp,
            overall_rating=ratings[0],
            content_rating=ratings[1],
            instructor_rating=ratings[2],
            organization_rating=ratings[3],
            comments=str(request.data.get("comments", "")).strip(),
            suggestions=str(request.data.get("suggestions", "")).strip(),
        )
        return Response(BootcampFeedbackSerializer(feedback).data, status=status.HTTP_201_CREATED)


class EnrollmentListView(generics.ListAPIView):
    serializer_class = EnrollmentSerializer
    permission_classes = [permissions.IsAuthenticated, IsLead]
    queryset = Enrollment.objects.select_related("user", "course")


class EnrollmentDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = EnrollmentUpdateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = Enrollment.objects.select_related("course", "user")
        if self.request.user.role == User.Role.STUDENT:
            return queryset.filter(user=self.request.user)
        if self.request.user.role == User.Role.LEAD:
            return queryset
        return queryset.none()


class BootcampRegistrationListView(generics.ListAPIView):
    serializer_class = BootcampRegistrationSerializer
    permission_classes = [permissions.IsAuthenticated, IsLead]
    queryset = BootcampRegistration.objects.select_related("user", "bootcamp")


class HackathonListCreateView(LeadWriteListCreateView):
    queryset = Hackathon.objects.all()
    model = Hackathon
    serializer_class = HackathonSerializer


class HackathonDetailView(LeadWriteDetailView):
    queryset = Hackathon.objects.all()
    model = Hackathon
    serializer_class = HackathonSerializer

    def perform_update(self, serializer):
        was_published = serializer.instance.results_published
        previous_reveal = serializer.instance.problem_statement_reveal_at
        previous_rounds = list(serializer.instance.rounds or [])
        hackathon = serializer.save()
        schedule_changes = []
        if previous_reveal != hackathon.problem_statement_reveal_at:
            if hackathon.problem_statement_reveal_at:
                reveal_label = timezone.localtime(hackathon.problem_statement_reveal_at).strftime("%d %B %Y, %I:%M %p")
                schedule_changes.append((
                    "Problem statement reveal time changed",
                    "The problem statements reveal time for {} has changed to {}.".format(hackathon.title, reveal_label),
                ))
            else:
                schedule_changes.append((
                    "Problem statement reveal time changed",
                    "The problem statement reveal time for {} has been cleared. Contact the lead for the updated schedule.".format(hackathon.title),
                ))

        def normalized_time(value):
            if not value:
                return None
            parsed = parse_datetime(value) if isinstance(value, str) else value
            if parsed and hasattr(parsed, "isoformat"):
                return parsed.isoformat()
            return str(value)

        def human_time(value):
            parsed = parse_datetime(value) if isinstance(value, str) else value
            if parsed and hasattr(parsed, "isoformat"):
                if timezone.is_naive(parsed):
                    parsed = timezone.make_aware(parsed)
                return timezone.localtime(parsed).strftime("%d %B %Y, %I:%M %p")
            return str(value or "not scheduled")

        old_round_map = {item.get("name"): item for item in previous_rounds}
        new_round_map = {item.get("name"): item for item in (hackathon.rounds or [])}
        schedule_fields = (
            ("starts_at", "start time"),
            ("ends_at", "end time"),
            ("submission_deadline", "submission deadline"),
        )
        for round_name in old_round_map.keys() | new_round_map.keys():
            old_round = old_round_map.get(round_name)
            new_round = new_round_map.get(round_name)
            if old_round and not new_round:
                schedule_changes.append((
                    "Hackathon round removed",
                    "{} has been removed from the schedule for {}.".format(round_name, hackathon.title),
                ))
                continue
            if new_round and not old_round:
                schedule_changes.append((
                    "New hackathon round scheduled",
                    "{} is scheduled for {} from {} to {}. Submission deadline: {}.".format(
                        round_name, hackathon.title, human_time(new_round.get("starts_at")),
                        human_time(new_round.get("ends_at")), human_time(new_round.get("submission_deadline")),
                    ),
                ))
                continue
            for field_name, label in schedule_fields:
                if normalized_time(old_round.get(field_name)) != normalized_time(new_round.get(field_name)):
                    schedule_changes.append((
                        "{} {} updated".format(round_name, label.title()),
                        "The {} for {} in {} has changed to {}.".format(
                            label, round_name, hackathon.title, human_time(new_round.get(field_name)),
                        ),
                    ))
        if was_published != hackathon.results_published:
            HackathonAuditLog.objects.create(
                actor=self.request.user,
                hackathon=hackathon,
                action="results_published" if hackathon.results_published else "results_unpublished",
            )
        if not was_published and hackathon.results_published:
            user_ids = HackathonRegistration.objects.filter(
                hackathon=hackathon
            ).values_list("user_id", flat=True).distinct()
            HackathonNotification.objects.bulk_create([
                HackathonNotification(
                    recipient_id=user_id, hackathon=hackathon,
                    title="Results are published",
                    message="Results for {} are now available.".format(hackathon.title),
                    kind="results",
                ) for user_id in user_ids
            ])
        if schedule_changes:
            user_ids = HackathonRegistration.objects.filter(
                hackathon=hackathon
            ).values_list("user_id", flat=True).distinct()
            notifications = []
            for title, message in schedule_changes:
                for user_id in user_ids:
                    if not HackathonNotification.objects.filter(
                        recipient_id=user_id, hackathon=hackathon, title=title, message=message,
                    ).exists():
                        notifications.append(HackathonNotification(
                            recipient_id=user_id, hackathon=hackathon,
                            title=title, message=message, kind="schedule",
                        ))
            if notifications:
                HackathonNotification.objects.bulk_create(notifications)
            HackathonAuditLog.objects.create(
                actor=self.request.user, hackathon=hackathon,
                action="schedule_updated", details={"changes": [title for title, _ in schedule_changes]},
            )


class HackathonFeedbackManageView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def get(self, request, pk):
        hackathon = get_feedback_hackathon_for_lead(request, pk)
        form = HackathonFeedbackForm.objects.filter(hackathon=hackathon).first()
        return Response(
            HackathonFeedbackFormSerializer(form).data if form else None
        )

    def post(self, request, pk):
        hackathon = get_feedback_hackathon_for_lead(request, pk)
        with transaction.atomic():
            form, created = HackathonFeedbackForm.objects.get_or_create(
                hackathon=hackathon,
                defaults={
                    "created_by": request.user,
                    "title": "{} Feedback".format(hackathon.title),
                },
            )
            if created:
                HackathonFeedbackQuestion.objects.bulk_create([
                    HackathonFeedbackQuestion(
                        form=form,
                        order=index,
                        options=question.get("options", []),
                        **{
                            key: value
                            for key, value in question.items()
                            if key != "options"
                        }
                    )
                    for index, question in enumerate(DEFAULT_FEEDBACK_QUESTIONS)
                ])
        form.refresh_from_db()
        return Response(
            HackathonFeedbackFormSerializer(form).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def patch(self, request, pk):
        hackathon = get_feedback_hackathon_for_lead(request, pk)
        form = get_object_or_404(HackathonFeedbackForm, hackathon=hackathon)
        serializer = HackathonFeedbackFormUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        questions = data["questions"]
        if (
            form.status == HackathonFeedbackForm.Status.PUBLISHED
            and not questions
        ):
            raise ValidationError(
                {"questions": "A published feedback form must have at least one question."}
            )
        existing_questions = {
            question.id: question
            for question in form.questions.all()
        }
        unknown_ids = [
            item["id"] for item in questions
            if "id" in item and item["id"] not in existing_questions
        ]
        if unknown_ids:
            raise ValidationError({"questions": "A question does not belong to this feedback form."})

        with transaction.atomic():
            if "title" in data:
                form.title = data["title"]
            if "welcome_message" in data:
                form.welcome_message = data["welcome_message"]
            form.save()

            retained_ids = []
            for index, item in enumerate(questions):
                question_data = dict(item)
                question_data.pop("id", None)
                question_data["order"] = index
                question = existing_questions.get(item.get("id"))
                if question:
                    for field, value in question_data.items():
                        setattr(question, field, value)
                    question.is_active = True
                    question.save()
                    retained_ids.append(question.id)
                else:
                    question = HackathonFeedbackQuestion.objects.create(
                        form=form, **question_data
                    )
                    retained_ids.append(question.id)
            form.questions.exclude(pk__in=retained_ids).update(is_active=False)

        form.refresh_from_db()
        return Response(HackathonFeedbackFormSerializer(form).data)


class HackathonFeedbackPublishView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def post(self, request, pk):
        hackathon = get_feedback_hackathon_for_lead(request, pk)
        form = get_object_or_404(HackathonFeedbackForm, hackathon=hackathon)
        if not form.questions.filter(is_active=True).exists():
            raise ValidationError({"detail": "Add at least one question before publishing."})
        form.status = HackathonFeedbackForm.Status.PUBLISHED
        form.published_at = timezone.now()
        form.closed_at = None
        form.save(update_fields=["status", "published_at", "closed_at", "updated_at"])
        return Response(HackathonFeedbackFormSerializer(form).data)


class HackathonFeedbackCloseView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def post(self, request, pk):
        hackathon = get_feedback_hackathon_for_lead(request, pk)
        form = get_object_or_404(HackathonFeedbackForm, hackathon=hackathon)
        if form.status != HackathonFeedbackForm.Status.PUBLISHED:
            raise ValidationError({"detail": "Only a published feedback form can be closed."})
        form.status = HackathonFeedbackForm.Status.CLOSED
        form.closed_at = timezone.now()
        form.save(update_fields=["status", "closed_at", "updated_at"])
        return Response(HackathonFeedbackFormSerializer(form).data)


class HackathonFeedbackResponsesView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def get(self, request, pk):
        hackathon = get_feedback_hackathon_for_lead(request, pk)
        form = HackathonFeedbackForm.objects.filter(hackathon=hackathon).first()
        registrations = list(
            HackathonRegistration.objects.filter(
                hackathon=hackathon,
                payment_status=HackathonRegistration.PaymentStatus.CONFIRMED,
            ).select_related("user", "team")
        )
        responses = {}
        if form:
            responses = {
                response.student_id: response
                for response in form.responses.all()
            }

        results = []
        for registration in registrations:
            user = registration.user
            feedback_response = responses.get(user.id)
            results.append({
                "student_id": user.id,
                "student_name": user.full_name or user.username,
                "roll_number": user.username,
                "team_name": (
                    registration.team.name if registration.team else registration.team_name
                ),
                "status": "submitted" if feedback_response else "pending",
                "response_id": feedback_response.id if feedback_response else None,
                "submitted_at": (
                    feedback_response.submitted_at.isoformat()
                    if feedback_response else None
                ),
            })

        filter_status = request.query_params.get("status", "all")
        if filter_status not in {"all", "submitted", "pending"}:
            raise ValidationError({"status": "Use all, submitted, or pending."})
        if filter_status != "all":
            results = [row for row in results if row["status"] == filter_status]
        search = request.query_params.get("search", "").strip().casefold()
        if search:
            results = [
                row for row in results
                if search in row["student_name"].casefold()
                or search in row["roll_number"].casefold()
                or search in row["team_name"].casefold()
            ]
        team_filter = request.query_params.get("team", "").strip().casefold()
        if team_filter:
            results = [
                row for row in results
                if row["team_name"].casefold() == team_filter
            ]
        ordering = request.query_params.get("ordering", "-submitted_at")
        if ordering not in {"submitted_at", "-submitted_at"}:
            raise ValidationError({"ordering": "Use submitted_at or -submitted_at."})
        results.sort(
            key=lambda row: row["submitted_at"] or "",
            reverse=ordering == "-submitted_at",
        )

        submitted_count = sum(
            registration.user_id in responses for registration in registrations
        )
        total_count = len(registrations)
        teams = sorted({
            registration.team.name if registration.team else registration.team_name
            for registration in registrations
        }, key=str.casefold)
        analytics = []
        if form:
            question_groups = {}
            for answer in HackathonFeedbackAnswer.objects.filter(
                response__form=form
            ).order_by("question__order", "id").iterator():
                value = answer.value
                if value is None or value == "" or value == []:
                    continue
                key = (
                    answer.question_id,
                    answer.question_text_snapshot,
                    answer.answer_type_snapshot,
                    tuple(answer.options_snapshot or []),
                )
                group = question_groups.setdefault(key, {
                    "question": answer.question_text_snapshot,
                    "answer_type": answer.answer_type_snapshot,
                    "responses": 0,
                    "rating_total": 0,
                    "rating_count": 0,
                    "distribution": {},
                })
                group["responses"] += 1
                if answer.answer_type_snapshot == HackathonFeedbackQuestion.AnswerType.RATING:
                    if isinstance(value, int) and not isinstance(value, bool):
                        group["rating_total"] += value
                        group["rating_count"] += 1
                if answer.answer_type_snapshot in {
                    HackathonFeedbackQuestion.AnswerType.SINGLE_CHOICE,
                    HackathonFeedbackQuestion.AnswerType.MULTIPLE_CHOICE,
                    HackathonFeedbackQuestion.AnswerType.RATING,
                    HackathonFeedbackQuestion.AnswerType.YES_NO,
                    HackathonFeedbackQuestion.AnswerType.EMOJI_RATING,
                }:
                    distribution_values = value if isinstance(value, list) else [value]
                    for item in distribution_values:
                        label = (
                            "Yes" if item is True else "No" if item is False
                            else str(item)
                        )
                        group["distribution"][label] = (
                            group["distribution"].get(label, 0) + 1
                        )
            for group in question_groups.values():
                analytics.append({
                    "question": group["question"],
                    "answer_type": group["answer_type"],
                    "responses": group["responses"],
                    "average_rating": (
                        round(group["rating_total"] / group["rating_count"], 2)
                        if group["rating_count"] else None
                    ),
                    "distribution": [
                        {"label": label, "count": count}
                        for label, count in group["distribution"].items()
                    ],
                })
        return Response({
            "form_status": form.status if form else None,
            "total_registrations": total_count,
            "submitted_count": submitted_count,
            "pending_count": total_count - submitted_count,
            "response_rate": round(submitted_count * 100 / total_count, 1) if total_count else 0,
            "teams": teams,
            "analytics": analytics,
            "results": results,
        })


class HackathonFeedbackResponseDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def get(self, request, pk, response_id):
        hackathon = get_feedback_hackathon_for_lead(request, pk)
        feedback_response = get_object_or_404(
            HackathonFeedbackResponse.objects.select_related("student", "form")
            .prefetch_related("answers"),
            pk=response_id,
            form__hackathon=hackathon,
        )
        registration = HackathonRegistration.objects.filter(
            hackathon=hackathon, user=feedback_response.student
        ).select_related("team").first()
        return Response({
            "id": feedback_response.id,
            "student_id": feedback_response.student_id,
            "student_name": (
                feedback_response.student.full_name
                or feedback_response.student.username
            ),
            "roll_number": feedback_response.student.username,
            "team_name": (
                registration.team.name if registration and registration.team
                else registration.team_name if registration else ""
            ),
            "submitted_at": feedback_response.submitted_at.isoformat(),
            "answers": [{
                "question_text": answer.question_text_snapshot,
                "answer_type": answer.answer_type_snapshot,
                "options": answer.options_snapshot,
                "value": answer.value,
            } for answer in feedback_response.answers.all()],
        })


class StudentHackathonFeedbackView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def get(self, request, pk):
        hackathon, _ = get_feedback_student_registration(request, pk)
        form = HackathonFeedbackForm.objects.filter(hackathon=hackathon).first()
        if not form:
            return Response({"available": False, "status": "unavailable"})
        if form.status != HackathonFeedbackForm.Status.PUBLISHED:
            return Response({
                "available": False,
                "status": form.status,
                "title": form.title,
            })
        existing_response = form.responses.filter(student=request.user).first()
        if existing_response:
            return Response({
                "available": True,
                "submitted": True,
                "submitted_at": existing_response.submitted_at.isoformat(),
            })
        return Response({
            "available": True,
            "submitted": False,
            "form": HackathonFeedbackFormSerializer(form).data,
        })

    def post(self, request, pk):
        hackathon, _ = get_feedback_student_registration(request, pk)
        form = get_object_or_404(HackathonFeedbackForm, hackathon=hackathon)
        if form.status != HackathonFeedbackForm.Status.PUBLISHED:
            raise ValidationError({"detail": "This feedback form is not accepting responses."})
        submission = HackathonFeedbackSubmissionSerializer(data=request.data)
        submission.is_valid(raise_exception=True)
        submitted_answers = submission.validated_data["answers"]
        submitted_ids = [answer["question_id"] for answer in submitted_answers]
        if len(submitted_ids) != len(set(submitted_ids)):
            raise ValidationError({"answers": "A question can only be answered once."})
        questions = list(form.questions.filter(is_active=True))
        if not questions:
            raise ValidationError({"detail": "This feedback form has no active questions."})
        question_map = {question.id: question for question in questions}
        if any(question_id not in question_map for question_id in submitted_ids):
            raise ValidationError({"answers": "An answer refers to an unavailable question."})
        values = {answer["question_id"]: answer["value"] for answer in submitted_answers}
        cleaned_answers = []
        for question in questions:
            value = validate_feedback_answer(question, values.get(question.id))
            cleaned_answers.append((question, value))

        try:
            with transaction.atomic():
                locked_form = HackathonFeedbackForm.objects.select_for_update().get(
                    pk=form.pk
                )
                if locked_form.status != HackathonFeedbackForm.Status.PUBLISHED:
                    raise ValidationError(
                        {"detail": "This feedback form is not accepting responses."}
                    )
                feedback_response = HackathonFeedbackResponse.objects.create(
                    form=locked_form, student=request.user
                )
                HackathonFeedbackAnswer.objects.bulk_create([
                    HackathonFeedbackAnswer(
                        response=feedback_response,
                        question=question,
                        question_text_snapshot=question.text,
                        answer_type_snapshot=question.answer_type,
                        options_snapshot=question.options,
                        value=value,
                    )
                    for question, value in cleaned_answers
                ])
        except IntegrityError:
            raise ValidationError(
                {"detail": "You have already submitted feedback for this hackathon."}
            )
        return Response(
            {
                "detail": "Feedback submitted successfully.",
                "submitted_at": feedback_response.submitted_at.isoformat(),
            },
            status=status.HTTP_201_CREATED,
        )


class HackathonRegisterView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request, pk):
        hackathon = get_object_or_404(Hackathon, pk=pk, is_published=True)
        if not hackathon.allow_teams and not hackathon.allow_solo:
            raise ValidationError({"detail": "This hackathon is not accepting registrations."})
        if not hackathon.registration_open():
            raise ValidationError({"detail": "Registration for this hackathon has closed."})
        serializer = HackathonRegistrationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        existing = HackathonRegistration.objects.filter(user=request.user, hackathon=hackathon).first()
        if existing:
            return Response(HackathonRegistrationSerializer(existing).data, status=status.HTTP_200_OK)
        selected_domains = validate_selected_domains(
            hackathon, serializer.validated_data["selected_domain_ids"]
        )
        if Team.objects.filter(hackathon=hackathon, name__iexact=serializer.validated_data["team_name"].strip()).exists():
            raise ValidationError({"team_name": "That team name is already in use for this hackathon."})
        code = secrets.token_urlsafe(18)
        with transaction.atomic():
            locked_hackathon = Hackathon.objects.select_for_update().get(pk=hackathon.pk)
            if not locked_hackathon.is_published:
                raise ValidationError({"detail": "This hackathon is not accepting registrations."})
            if not locked_hackathon.allow_teams and not locked_hackathon.allow_solo:
                raise ValidationError({"detail": "This hackathon is not accepting registrations."})
            if not locked_hackathon.registration_open():
                raise ValidationError({"detail": "Registration for this hackathon has closed."})
            existing = HackathonRegistration.objects.filter(
                user=request.user, hackathon=locked_hackathon
            ).first()
            if existing:
                return Response(HackathonRegistrationSerializer(existing).data, status=status.HTTP_200_OK)
            if Team.objects.filter(
                hackathon=locked_hackathon,
                name__iexact=serializer.validated_data["team_name"].strip(),
            ).exists():
                raise ValidationError({"team_name": "That team name is already in use for this hackathon."})
            if locked_hackathon.registration_limit and Team.objects.filter(
                hackathon=locked_hackathon
            ).count() >= locked_hackathon.registration_limit:
                raise ValidationError({"detail": "This hackathon has reached its registration limit."})
            team = Team.objects.create(
                hackathon=locked_hackathon,
                name=serializer.validated_data["team_name"].strip(),
                leader=request.user,
                selected_domain=selected_domains[0] if selected_domains else None,
            )
            if hackathon.allow_teams:
                TeamInvitation.objects.create(
                    team=team, code_digest=hashlib.sha256(code.encode("utf-8")).hexdigest(),
                    created_by=request.user, expires_at=timezone.now() + timedelta(days=14),
                )
            TeamMembership.objects.create(team=team, hackathon=hackathon, user=request.user)
            registration = HackathonRegistration.objects.create(
                user=request.user, hackathon=hackathon,
                team_name=team.name, team=team,
                payment_status=(HackathonRegistration.PaymentStatus.AWAITING_PAYMENT
                                if locked_hackathon.registration_fee_enabled
                                else HackathonRegistration.PaymentStatus.CONFIRMED),
            )
            registration.selected_domains.set(selected_domains)
            if not locked_hackathon.registration_fee_enabled:
                HackathonNotification.objects.create(
                    recipient=request.user, hackathon=hackathon,
                    title="Hackathon registration confirmed",
                    message="Your team {} is registered for {}.".format(team.name, hackathon.title),
                    kind="registration",
                )
        data = HackathonRegistrationSerializer(registration).data
        if hackathon.allow_teams:
            data["team_invite_code"] = code
        return Response(
            data, status=status.HTTP_201_CREATED,
        )


class HackathonTeamListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        hackathon = get_object_or_404(Hackathon, pk=pk)
        teams = Team.objects.filter(hackathon=hackathon).select_related(
            "selected_domain", "selected_problem_statement"
        ).prefetch_related("memberships__user", "registrations__submissions__files")
        if request.user.role == User.Role.STUDENT:
            teams = teams.filter(memberships__user=request.user)
        elif request.user.role != User.Role.LEAD:
            raise ValidationError("Your account cannot view hackathon teams.")
        return Response(TeamSerializer(teams.distinct(), many=True, context={"request": request}).data)

    def post(self, request, pk):
        if request.user.role != User.Role.STUDENT:
            raise ValidationError("Only students can create participation teams.")
        hackathon = get_object_or_404(Hackathon, pk=pk, is_published=True)
        if not hackathon.allow_teams and not hackathon.allow_solo:
            raise ValidationError({"detail": "This hackathon is not accepting registrations."})
        if not hackathon.registration_open():
            raise ValidationError({"detail": "Registration for this hackathon is closed."})
        serializer = TeamCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        selected_domains = validate_selected_domains(
            hackathon, serializer.validated_data["selected_domain_ids"]
        )
        if HackathonRegistration.objects.filter(hackathon=hackathon, user=request.user).exists():
            raise ValidationError({"detail": "You already belong to a team for this hackathon."})
        if Team.objects.filter(hackathon=hackathon, name__iexact=serializer.validated_data["name"].strip()).exists():
            raise ValidationError({"name": "That team name is already in use for this hackathon."})
        code = secrets.token_urlsafe(18)
        with transaction.atomic():
            locked_hackathon = Hackathon.objects.select_for_update().get(pk=hackathon.pk)
            if not locked_hackathon.is_published:
                raise ValidationError({"detail": "This hackathon is not accepting registrations."})
            if not locked_hackathon.allow_teams and not locked_hackathon.allow_solo:
                raise ValidationError({"detail": "This hackathon is not accepting registrations."})
            if not locked_hackathon.registration_open():
                raise ValidationError({"detail": "Registration for this hackathon has closed."})
            if HackathonRegistration.objects.filter(
                hackathon=locked_hackathon, user=request.user
            ).exists():
                raise ValidationError({"detail": "You already belong to a team for this hackathon."})
            if Team.objects.filter(
                hackathon=locked_hackathon,
                name__iexact=serializer.validated_data["name"].strip(),
            ).exists():
                raise ValidationError({"name": "That team name is already in use for this hackathon."})
            if locked_hackathon.registration_limit and Team.objects.filter(
                hackathon=locked_hackathon
            ).count() >= locked_hackathon.registration_limit:
                raise ValidationError({"detail": "This hackathon has reached its registration limit."})
            team = Team.objects.create(
                hackathon=locked_hackathon, name=serializer.validated_data["name"].strip(), leader=request.user,
                selected_domain=selected_domains[0] if selected_domains else None,
            )
            if hackathon.allow_teams:
                TeamInvitation.objects.create(
                    team=team, code_digest=hashlib.sha256(code.encode("utf-8")).hexdigest(),
                    created_by=request.user, expires_at=timezone.now() + timedelta(days=14),
                )
            TeamMembership.objects.create(team=team, hackathon=hackathon, user=request.user)
            registration = HackathonRegistration.objects.create(
                user=request.user, hackathon=hackathon, team=team, team_name=team.name,
                payment_status=(HackathonRegistration.PaymentStatus.AWAITING_PAYMENT
                                if locked_hackathon.registration_fee_enabled
                                else HackathonRegistration.PaymentStatus.CONFIRMED),
            )
            registration.selected_domains.set(selected_domains)
            if not locked_hackathon.registration_fee_enabled:
                HackathonNotification.objects.create(
                    recipient=request.user, hackathon=hackathon,
                    title="Hackathon registration confirmed",
                    message="Your team {} is registered for {}.".format(team.name, hackathon.title),
                    kind="registration",
                )
        data = TeamSerializer(team, context={"request": request}).data
        if hackathon.allow_teams:
            data["invite_code"] = code
        return Response(data, status=status.HTTP_201_CREATED)


class TeamInviteView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request, pk):
        with transaction.atomic():
            initial_team = get_object_or_404(Team.objects.only("hackathon_id"), pk=pk)
            Hackathon.objects.select_for_update().get(pk=initial_team.hackathon_id)
            team = get_object_or_404(
                Team.objects.select_for_update().select_related("hackathon"), pk=pk
            )
            if team.leader_id != request.user.id:
                raise ValidationError("Only the team leader can create invitations.")
            if hasattr(team, "payment"):
                raise ValidationError("This team's roster is locked after payment starts.")
            if not team.hackathon.allow_teams:
                raise ValidationError("Team participation is disabled for this hackathon.")
            if not team.hackathon.registration_open() and not team.hackathon.allow_team_changes_after_deadline:
                raise ValidationError("Team changes are closed for this hackathon.")
            code = secrets.token_urlsafe(18)
            digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
            expires_at = timezone.now() + timedelta(days=14)
            TeamInvitation.objects.create(
                team=team, code_digest=digest, created_by=request.user,
                expires_at=expires_at,
            )
        return Response({"invite_code": code, "expires_at": expires_at})


class TeamJoinView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request):
        serializer = TeamJoinSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        digest = hashlib.sha256(serializer.validated_data["invite_code"].encode("utf-8")).hexdigest()
        with transaction.atomic():
            invitation_preview = TeamInvitation.objects.filter(code_digest=digest).values("team_id").first()
            legacy_preview = None if invitation_preview else Team.objects.filter(
                invite_code_digest=digest
            ).values("id", "hackathon_id").first()
            team_id = invitation_preview["team_id"] if invitation_preview else (legacy_preview["id"] if legacy_preview else None)
            if not team_id:
                raise ValidationError({"invite_code": "This team invitation is invalid or expired."})
            team_hackathon_id = Team.objects.filter(pk=team_id).values_list("hackathon_id", flat=True).first()
            if not team_hackathon_id:
                raise ValidationError({"invite_code": "This team invitation is invalid or expired."})
            Hackathon.objects.select_for_update().get(pk=team_hackathon_id)
            team = get_object_or_404(
                Team.objects.select_for_update().select_related("hackathon"), pk=team_id
            )
            invitation = TeamInvitation.objects.select_for_update().filter(
                code_digest=digest, used_at__isnull=True, expires_at__gt=timezone.now(),
                team=team,
            ).first()
            if not invitation and team.invite_code_digest != digest:
                raise ValidationError({"invite_code": "This team invitation is invalid or expired."})
            hackathon = team.hackathon
            if hasattr(team, "payment"):
                raise ValidationError("This team's roster is locked after payment starts.")
            if not hackathon.allow_teams:
                raise ValidationError("Team participation is disabled for this hackathon.")
            requested_domains = serializer.validated_data["selected_domain_ids"]
            team_domain_ids = set(HackathonRegistration.objects.filter(
                team=team
            ).values_list("selected_domains__id", flat=True).distinct()) - {None}
            if team.selected_domain_id:
                team_domain_ids.add(team.selected_domain_id)
            if team_domain_ids:
                if len(team_domain_ids) != 1:
                    raise ValidationError({"detail": "This team has inconsistent saved domains. Ask a lead to review it before adding members."})
                team_domain_id = next(iter(team_domain_ids))
                if requested_domains and requested_domains != [team_domain_id]:
                    raise ValidationError({"selected_domain_ids": "This team already has a selected domain. New members must use the team's domain."})
                selected_domains = [get_object_or_404(HackathonDomain, pk=team_domain_id, hackathon=hackathon)]
            else:
                selected_domains = validate_selected_domains(hackathon, requested_domains)
            if not team.selected_domain_id and selected_domains:
                team.selected_domain = selected_domains[0]
                team.save(update_fields=["selected_domain"])
            if not hackathon.is_published:
                raise ValidationError("This hackathon is not accepting team members yet.")
            if not hackathon.registration_open() and not hackathon.allow_team_changes_after_deadline:
                raise ValidationError("Team changes are closed for this hackathon.")
            if HackathonRegistration.objects.filter(hackathon=hackathon, user=request.user).exists():
                raise ValidationError("You are already registered for this hackathon.")
            if team.memberships.count() >= hackathon.max_team_size:
                raise ValidationError("This team is full.")
            TeamMembership.objects.create(team=team, hackathon=hackathon, user=request.user)
            registration = HackathonRegistration.objects.create(
                user=request.user, hackathon=hackathon, team=team, team_name=team.name,
                payment_status=(HackathonRegistration.PaymentStatus.AWAITING_PAYMENT
                                if hackathon.registration_fee_enabled
                                else HackathonRegistration.PaymentStatus.CONFIRMED),
            )
            registration.selected_domains.set(selected_domains)
            if invitation:
                invitation.used_at = timezone.now()
                invitation.save(update_fields=["used_at"])
            HackathonNotification.objects.create(
                recipient=request.user, hackathon=hackathon, title="You joined a hackathon team",
                message="You are now a member of {}.".format(team.name), kind="team",
            )
        return Response(TeamSerializer(team, context={"request": request}).data, status=status.HTTP_201_CREATED)


class TeamLeaveView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request, pk):
        with transaction.atomic():
            initial_team = get_object_or_404(Team.objects.only("hackathon_id"), pk=pk)
            Hackathon.objects.select_for_update().get(pk=initial_team.hackathon_id)
            team = get_object_or_404(
                Team.objects.select_for_update().select_related("hackathon"), pk=pk
            )
            if hasattr(team, "payment"):
                raise ValidationError("This team's roster is locked after payment starts.")
            membership = get_object_or_404(TeamMembership, team=team, user=request.user)
            if team.leader_id == request.user.id and team.memberships.exclude(user=request.user).exists():
                raise ValidationError("Transfer team leadership before leaving the team.")
            registration = HackathonRegistration.objects.filter(team=team, user=request.user).first()
            if registration and registration.submissions.exists():
                raise ValidationError("You cannot leave after your team has submitted work.")
            membership.delete()
            if registration:
                registration.delete()
            if not team.memberships.exists():
                team.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TeamLeadershipView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request, pk):
        try:
            new_leader_id = int(request.data.get("user_id"))
        except (TypeError, ValueError):
            raise ValidationError({"user_id": "Select a current team member."})
        with transaction.atomic():
            initial_team = get_object_or_404(Team.objects.only("hackathon_id"), pk=pk)
            Hackathon.objects.select_for_update().get(pk=initial_team.hackathon_id)
            team = get_object_or_404(Team.objects.select_for_update(), pk=pk)
            if team.leader_id != request.user.id:
                raise ValidationError("Only the team leader can transfer leadership.")
            if hasattr(team, "payment"):
                raise ValidationError("Team leadership cannot change while payment is pending or complete.")
            if not TeamMembership.objects.filter(team=team, user_id=new_leader_id).exists():
                raise ValidationError({"user_id": "The new leader must be a current team member."})
            team.leader_id = new_leader_id
            team.save(update_fields=["leader"])
        return Response(TeamSerializer(team, context={"request": request}).data)


class TeamPaymentOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "payment_order"

    def post(self, request, pk):
        payment, created = create_or_reuse_order(pk, request.user)
        if payment.status == TeamPayment.Status.SUCCESSFUL:
            return Response({"payment": serialize_payment(payment), "already_paid": True})
        from django.conf import settings
        return Response({
            "payment": serialize_payment(payment),
            "key_id": settings.RAZORPAY_KEY_ID,
            "checkout_name": payment.hackathon.title,
            "description": "Team registration · {} participant(s)".format(payment.participant_count),
            "created": created,
        })


class TeamPaymentVerifyView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "payment_verify"

    def post(self, request, pk):
        payment = get_object_or_404(
            TeamPayment.objects.select_related("team", "hackathon"), team_id=pk
        )
        if payment.paying_user_id != request.user.id and payment.team.leader_id != request.user.id:
            raise ValidationError({"detail": "You cannot access this team payment."})
        payment = verify_checkout(
            payment,
            request.data.get("razorpay_order_id", ""),
            request.data.get("razorpay_payment_id", ""),
            request.data.get("razorpay_signature", ""),
        )
        return Response({"payment": serialize_payment(payment)})


class TeamPaymentStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "payment_status"

    def get(self, request, pk):
        payment = get_object_or_404(
            TeamPayment.objects.select_related("team", "hackathon"), team_id=pk
        )
        if not TeamMembership.objects.filter(team=payment.team, user=request.user).exists():
            raise ValidationError({"detail": "You cannot access this team payment."})
        payment = reconcile_payment(payment)
        return Response({"payment": serialize_payment(payment)})


@method_decorator(csrf_exempt, name="dispatch")
class RazorpayWebhookView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        from django.conf import settings
        from .payments import verify_webhook_signature
        signature = request.headers.get("X-Razorpay-Signature", "")
        # Signature validation happens against the exact raw body before parsing.
        if not verify_webhook_signature(request.body, signature):
            return Response({"detail": "Invalid webhook signature."}, status=status.HTTP_400_BAD_REQUEST)
        result = process_webhook(
            request.body, request.headers.get("X-Razorpay-Event-Id"), signature
        )
        return Response(result)


class MyTeamPaymentsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def get(self, request):
        payments = TeamPayment.objects.filter(
            team__memberships__user=request.user
        ).select_related("team", "hackathon").distinct().order_by("-created_at")
        return Response([serialize_payment(payment) for payment in payments])


class LeadPaymentsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "payment_report"

    def get(self, request):
        return Response(lead_payment_report(request.user, request.query_params))


class PaymentRefundView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "payment_refund"

    def post(self, request, pk):
        reason = str(request.data.get("reason", "")).strip()
        if len(reason) > 500:
            raise ValidationError({"reason": "Refund reason must be 500 characters or fewer."})
        refund = initiate_full_refund(pk, request.user, reason)
        return Response({
            "id": refund.id,
            "payment_id": refund.payment_id,
            "amount_paise": refund.amount_paise,
            "status": refund.status,
            "created_at": refund.created_at,
        }, status=status.HTTP_201_CREATED)


class HackathonProblemListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        hackathon = get_object_or_404(Hackathon, pk=pk)
        problems = ProblemStatement.objects.filter(hackathon=hackathon)
        if request.user.role != User.Role.LEAD:
            if not hackathon.is_published:
                raise Http404
            if hackathon.problem_statement_reveal_at and hackathon.problem_statement_reveal_at > timezone.now():
                return Response(
                    {"detail": "Problem statements are locked until the scheduled reveal time."},
                    status=status.HTTP_423_LOCKED,
                )
            problems = problems.filter(is_published=True)
        return Response(ProblemStatementSerializer(problems, many=True).data)

    def post(self, request, pk):
        if request.user.role != User.Role.LEAD:
            raise ValidationError("Lead access is required to manage problem statements.")
        hackathon = get_object_or_404(Hackathon, pk=pk)
        payload = request.data.copy()
        payload["hackathon"] = hackathon.pk
        if not payload.get("domain_id") and hackathon.domain_selection_mode == "single":
            fixed_domain = hackathon.domains.filter(is_available=True).first()
            if fixed_domain:
                payload["domain_id"] = fixed_domain.pk
        serializer = ProblemStatementSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data.get("domain"):
            raise ValidationError({"domain_id": "Choose a domain for this problem statement."})
        statement = serializer.save(created_by=request.user)
        HackathonAuditLog.objects.create(
            actor=request.user, hackathon=hackathon, action="problem_statement_created",
            details={"problem_statement_id": statement.pk},
        )
        return Response(ProblemStatementSerializer(statement).data, status=status.HTTP_201_CREATED)


class ProblemStatementDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ProblemStatementSerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = ProblemStatement.objects.select_related("hackathon", "created_by")

    def get_permissions(self):
        if self.request.method not in permissions.SAFE_METHODS and getattr(self.request.user, "role", None) != User.Role.LEAD:
            return [permissions.IsAuthenticated(), IsLead()]
        return super().get_permissions()

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.user.role != User.Role.LEAD:
            queryset = queryset.filter(
                hackathon__is_published=True,
                is_published=True,
            ).filter(
                Q(hackathon__problem_statement_reveal_at__isnull=True)
                | Q(hackathon__problem_statement_reveal_at__lte=timezone.now())
            )
        return queryset

    def perform_destroy(self, instance):
        if instance.selected_by_teams.exists():
            raise ValidationError("This problem statement is selected by a team and cannot be deleted. Unpublish it instead.")
        super().perform_destroy(instance)


class TeamProblemStatementSelectionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        team = get_object_or_404(Team.objects.select_related("hackathon", "selected_domain"), pk=pk)
        if request.user.role != User.Role.LEAD:
            if team.leader_id != request.user.id:
                raise ValidationError("Only the team leader can select a problem statement.")
            if not TeamMembership.objects.filter(team=team, user=request.user).exists():
                raise Http404
        hackathon = team.hackathon
        if hackathon.problem_statement_reveal_at and hackathon.problem_statement_reveal_at > timezone.now():
            raise ValidationError({"detail": "Problem statements are still locked."})
        try:
            problem_id = int(request.data.get("problem_statement_id"))
        except (TypeError, ValueError):
            raise ValidationError({"problem_statement_id": "Choose a published problem statement."})
        statement = get_object_or_404(
            ProblemStatement, pk=problem_id, hackathon=hackathon, is_published=True
        )
        domain_id = team.selected_domain_id or HackathonRegistration.objects.filter(
            team=team
        ).values_list("selected_domains__id", flat=True).exclude(
            selected_domains__id__isnull=True
        ).first()
        if not domain_id or statement.domain_id != domain_id:
            raise ValidationError({"problem_statement_id": "Choose a problem statement for your team's selected domain."})
        team.selected_problem_statement = statement
        team.save(update_fields=["selected_problem_statement", "updated_at"])
        return Response(TeamSerializer(team, context={"request": request}).data)


class HackathonLeaderboardView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        hackathon = get_object_or_404(Hackathon, pk=pk, is_published=True)
        if not hackathon.results_published:
            return Response({"published": False, "results": []})
        registrations = HackathonRegistration.objects.filter(hackathon=hackathon).select_related("user", "team")
        grouped = {}
        for registration in registrations:
            key = "team:{}".format(registration.team_id) if registration.team_id else "legacy:{}".format(registration.team_name.lower())
            row = grouped.setdefault(key, {
                "team_name": registration.team_name,
                "hackathon": hackathon.title,
                "members": [],
                "round_scores": {},
                "total_score": 0,
                "evaluation_status": "pending",
            })
            row["members"].append(registration.user.full_name)
            for submission in registration.submissions.all():
                if submission.evaluation_score is not None:
                    row["round_scores"][submission.round_name] = submission.evaluation_score
                    row["total_score"] += submission.evaluation_score
                    if submission.evaluation_status in ("accepted", "reviewed"):
                        row["evaluation_status"] = "evaluated"
        results = sorted(grouped.values(), key=lambda row: (-row["total_score"], row["team_name"].lower()))
        for rank, row in enumerate(results, start=1):
            row["rank"] = rank
            row["members"] = len(set(row["members"]))
        return Response({"published": True, "results": results})


class HackathonBannerView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        hackathon = get_object_or_404(Hackathon, pk=pk)
        if request.user.role != User.Role.LEAD and not hackathon.is_published:
            raise Http404
        if not hackathon.banner:
            raise Http404
        try:
            hackathon.banner.open("rb")
        except (FileNotFoundError, OSError):
            raise Http404
        filename = os.path.basename(hackathon.banner.name)
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return FileResponse(hackathon.banner, as_attachment=False, filename=filename, content_type=content_type)


class ProblemStatementReferenceDownloadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        statement = get_object_or_404(ProblemStatement.objects.select_related("hackathon"), pk=pk)
        is_lead = request.user.role == User.Role.LEAD
        is_participant = HackathonRegistration.objects.filter(
            hackathon=statement.hackathon, user=request.user
        ).exists()
        reveal_at = statement.hackathon.problem_statement_reveal_at
        is_locked = reveal_at and reveal_at > timezone.now()
        if not is_lead and (not statement.is_published or not is_participant or is_locked):
            raise Http404
        if not statement.reference_file:
            raise Http404
        try:
            statement.reference_file.open("rb")
        except (FileNotFoundError, OSError):
            raise Http404
        filename = os.path.basename(statement.reference_file.name)
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return FileResponse(statement.reference_file, as_attachment=True, filename=filename, content_type=content_type)


def normalize_certificate_signature(uploaded):
    if not uploaded or uploaded.size <= 0 or uploaded.size > 8 * 1024 * 1024:
        raise ValidationError({"signature_file": "Choose a non-empty PNG or PDF file under 8 MB."})
    raw = uploaded.read()
    if raw.startswith(b"%PDF-"):
        try:
            import pymupdf
            document = pymupdf.open(stream=raw, filetype="pdf")
            if not document.page_count:
                raise ValueError("The PDF has no pages.")
            page = document.load_page(0)
            bounds = page.rect
            if bounds.width <= 0 or bounds.height <= 0 or bounds.width > 3000 or bounds.height > 3000:
                raise ValueError("The PDF page dimensions are not supported.")
            scale = min(2.0, 1800.0 / max(bounds.width, bounds.height))
            raw = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True).tobytes("png")
            document.close()
        except ImportError as error:
            raise ValidationError({"signature_file": "PDF signatures are unavailable because PDF image conversion is not installed."}) from error
        except Exception as error:
            raise ValidationError({"signature_file": "The PDF signature could not be read."}) from error
    elif not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValidationError({"signature_file": "Signature files must be PNG images or PDF documents."})

    try:
        from PIL import Image
        from io import BytesIO
        with Image.open(BytesIO(raw)) as image:
            if image.width <= 0 or image.height <= 0 or image.width * image.height > 12000000:
                raise ValueError("Signature image dimensions are too large.")
            image.load()
            image = image.convert("RGBA")
            image.thumbnail((1200, 600), Image.LANCZOS)
            output = BytesIO()
            image.save(output, format="PNG", optimize=True)
            return output.getvalue()
    except Exception as error:
        raise ValidationError({"signature_file": "The signature image is invalid or could not be processed."}) from error


def signature_data_content(value, field_name):
    if not value:
        return None
    prefix = "data:image/png;base64,"
    if not isinstance(value, str) or not value.startswith(prefix) or len(value) > 3 * 1024 * 1024:
        raise ValidationError({field_name: "Upload a valid PNG or PDF signature image."})
    try:
        raw = base64.b64decode(value[len(prefix):], validate=True)
        if len(raw) > 2 * 1024 * 1024 or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid PNG data.")
        from PIL import Image
        from io import BytesIO
        with Image.open(BytesIO(raw)) as image:
            image.verify()
        return raw
    except Exception as error:
        raise ValidationError({field_name: "The signature image is invalid or too large."}) from error


class CertificateSignaturePreviewView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if request.user.role != User.Role.LEAD:
            raise ValidationError("Lead access is required to upload certificate signatures.")
        image = normalize_certificate_signature(request.FILES.get("signature_file"))
        return Response({"data": "data:image/png;base64,{}".format(base64.b64encode(image).decode("ascii"))})


class CertificateListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role == User.Role.LEAD:
            certificates = Certificate.objects.filter(
                Q(created_by=request.user) | Q(hackathon__created_by=request.user)
            ).distinct()
        elif request.user.role == User.Role.STUDENT:
            certificates = Certificate.objects.filter(
                recipient=request.user, status=Certificate.Status.PUBLISHED
            ).select_related("hackathon")
        else:
            certificates = Certificate.objects.none()

        status_filter = request.query_params.get("status")
        search = request.query_params.get("search", "").strip()
        hackathon_id = request.query_params.get("hackathon")
        if hackathon_id:
            try:
                certificates = certificates.filter(hackathon_id=int(hackathon_id))
            except (TypeError, ValueError):
                certificates = certificates.none()
        if status_filter in ("draft", "published", "revoked"):
            certificates = certificates.filter(status=status_filter)
        if search:
            certificates = certificates.filter(
                Q(recipient_name__icontains=search)
                | Q(certificate_id__icontains=search)
                | Q(event_name__icontains=search)
            )
        return Response(CertificateSerializer(certificates, many=True).data)

    def post(self, request):
        if request.user.role != User.Role.LEAD:
            raise ValidationError("Lead access is required to manage certificates.")

        recipients = request.data.get("recipients", [])
        if isinstance(recipients, str):
            try:
                recipients = json.loads(recipients)
            except (TypeError, ValueError):
                recipients = []
        if not isinstance(recipients, list) or not recipients:
            raise ValidationError({"recipients": "Select at least one recipient."})

        lead_signature = signature_data_content(
            request.data.get("community_lead_signature_data"), "community_lead_signature_data"
        )
        member_signature = signature_data_content(
            request.data.get("community_member_signature_data"), "community_member_signature_data"
        )

        base = {key: value for key, value in request.data.items() if key != "recipients"}
        allowed = {
            field.name for field in Certificate._meta.fields
            if field.name not in (
                "id", "certificate_id", "status", "created_by", "created_at",
                "updated_at", "published_at", "revoked_at", "revoked_reason", "recipient",
            )
        }
        base = {key: value for key, value in base.items() if key in allowed}
        for date_field in ("event_date", "completion_date", "issue_date"):
            if base.get(date_field):
                parsed_date = parse_date(str(base[date_field]))
                if not parsed_date:
                    raise ValidationError({date_field: "Enter a valid date in YYYY-MM-DD format."})
                base[date_field] = parsed_date
        for inherited_key in ("hackathon", "team", "team_name", "award_position", "college"):
            base.pop(inherited_key, None)
        required_text = ("certificate_type", "event_name", "title")
        missing = [field for field in required_text if not str(base.get(field, "")).strip()]
        if missing:
            raise ValidationError({missing[0]: "This field is required."})

        hackathon = None
        hackathon_id = request.data.get("hackathon_id")
        if hackathon_id:
            hackathon = get_object_or_404(Hackathon, pk=hackathon_id)
            if hackathon.created_by_id != request.user.id:
                raise ValidationError("You are not authorized to manage certificates for this event.")
            base["hackathon"] = hackathon
            base["event_name"] = hackathon.title
            base["event_date"] = timezone.localtime(hackathon.starts_at).date()
            base["completion_date"] = timezone.localtime(hackathon.ends_at).date()
            base["event_mode"] = hackathon.venue_or_mode or "Offline"

        base["signatory_name"] = str(base.get("signatory_name") or "").strip() or "Community Lead"
        base["signatory_designation"] = str(base.get("signatory_designation") or "").strip() or "Community Lead"
        base["second_signatory_name"] = str(base.get("second_signatory_name") or "").strip() or "Community Member"
        base["second_signatory_designation"] = (
            str(base.get("second_signatory_designation") or "").strip() or "Community Member"
        )

        replace = bool(request.data.get("replace"))
        created = []
        with transaction.atomic():
            for recipient in recipients:
                name = str(recipient.get("name") or recipient.get("full_name") or "").strip()
                if not name:
                    raise ValidationError({"recipients": "Every recipient needs a full name."})
                recipient_user = None
                recipient_id = str(recipient.get("id") or recipient.get("recipient_id") or "").strip()
                registration = None
                if recipient.get("user_id"):
                    recipient_user = get_object_or_404(User, pk=recipient["user_id"], role=User.Role.STUDENT)
                    if hackathon:
                        registration = HackathonRegistration.objects.filter(
                            hackathon=hackathon, user=recipient_user
                        ).select_related("team").first()
                        if not registration:
                            raise ValidationError({"recipients": "{} is not registered for this event.".format(name)})
                team = registration.team if registration else None
                if not registration and recipient.get("team_id"):
                    team = get_object_or_404(Team, pk=recipient["team_id"], hackathon=hackathon)
                team_name = (
                    team.name if team
                    else registration.team_name if registration
                    else str(recipient.get("team_name") or "").strip()
                )
                award_position = str(request.data.get("award_position") or "").strip()
                if recipient_user and hackathon and not replace:
                    duplicate = Certificate.objects.filter(
                        recipient=recipient_user,
                        hackathon=hackathon,
                        certificate_type=str(base.get("certificate_type") or ""),
                        award_position=award_position,
                    ).exclude(status=Certificate.Status.REVOKED)
                    if duplicate.exists():
                        continue
                if recipient_user and hackathon and replace:
                    previous = Certificate.objects.filter(
                        recipient=recipient_user,
                        hackathon=hackathon,
                        certificate_type=str(base.get("certificate_type") or ""),
                        award_position=award_position,
                    ).exclude(status=Certificate.Status.REVOKED)
                    for old_certificate in previous:
                        old_certificate.status = Certificate.Status.REVOKED
                        old_certificate.revoked_at = timezone.now()
                        old_certificate.revoked_reason = "Replaced by a newly generated certificate."
                        old_certificate.save(update_fields=["status", "revoked_at", "revoked_reason", "updated_at"])
                certificate_id = "SLTC-{}-{}".format(
                    timezone.now().strftime("%Y%m"),
                    secrets.token_hex(5).upper(),
                )
                while Certificate.objects.filter(certificate_id=certificate_id).exists():
                    certificate_id = "SLTC-{}-{}".format(
                        timezone.now().strftime("%Y%m"),
                        secrets.token_hex(5).upper(),
                    )
                certificate = Certificate.objects.create(
                    **base,
                    recipient=recipient_user,
                    recipient_name=name,
                    team=team,
                    team_name=team_name,
                    award_position=award_position,
                    registration_number=recipient_id,
                    department=str(recipient.get("department") or "").strip(),
                    college=CERTIFICATE_COLLEGE_NAME,
                    certificate_id=certificate_id,
                    created_by=request.user,
                    status=Certificate.Status.DRAFT,
                )
                signature_updates = []
                if lead_signature:
                    certificate.community_lead_signature.save(
                        "community-lead.png", ContentFile(lead_signature), save=False
                    )
                    signature_updates.append("community_lead_signature")
                if member_signature:
                    certificate.community_member_signature.save(
                        "community-member.png", ContentFile(member_signature), save=False
                    )
                    signature_updates.append("community_member_signature")
                if signature_updates:
                    certificate.save(update_fields=signature_updates)
                CertificateAudit.objects.create(
                    certificate=certificate,
                    actor=request.user,
                    action="created",
                    details={"recipient_name": name, "template": certificate.template},
                )
                created.append(certificate)
        return Response(CertificateSerializer(created, many=True).data, status=status.HTTP_201_CREATED)


class HackathonCertificateDashboardView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        hackathon = get_object_or_404(Hackathon, pk=pk)
        if request.user.role != User.Role.LEAD:
            raise ValidationError("Lead access is required to view certificate management.")
        if hackathon.created_by_id != request.user.id:
            raise ValidationError("You are not authorized to manage certificates for this event.")

        registrations = HackathonRegistration.objects.filter(hackathon=hackathon).select_related(
            "user", "team", "team__leader"
        ).prefetch_related("team__memberships__user")
        teams = Team.objects.filter(hackathon=hackathon).select_related("leader").prefetch_related(
            "memberships__user"
        )
        certificates = Certificate.objects.filter(hackathon=hackathon).select_related("hackathon", "team")
        individuals = [
            {
                "id": registration.user_id,
                "name": registration.user.full_name,
                "registration_number": registration.user.username,
                "team_id": registration.team_id,
                "team_name": registration.team_name,
                "participation_status": "registered",
            }
            for registration in registrations
        ]
        team_rows = [
            (lambda member_rows: {
                "id": team.id,
                "name": team.name,
                "leader": {"id": team.leader_id, "name": team.leader.full_name, "username": team.leader.username},
                "members": member_rows,
                "participation_status": "registered",
            })([
                {"id": membership.user_id, "name": membership.user.full_name, "username": membership.user.username}
                for membership in team.memberships.all()
            ] + ([{"id": team.leader_id, "name": team.leader.full_name, "username": team.leader.username}]
                 if not team.memberships.filter(user_id=team.leader_id).exists() else []))
            for team in teams
        ]
        return Response({
            "event": {
                "id": hackathon.id,
                "title": hackathon.title,
                "banner_download": "/api/hackathons/{}/banner/".format(hackathon.id) if hackathon.banner else None,
                "date": timezone.localtime(hackathon.starts_at).date(),
                "start_date": timezone.localtime(hackathon.starts_at).date(),
                "end_date": timezone.localtime(hackathon.ends_at).date(),
                "type": "Hackathon",
                "theme": hackathon.theme,
                "venue_or_mode": hackathon.venue_or_mode,
            },
            "summary": {
                "registered_participants": registrations.count(),
                "participating_students": len({row["id"] for row in individuals}),
                "participating_teams": teams.count(),
                "eligible_recipients": len(individuals),
                "certificates_generated": certificates.count(),
                "certificates_published": certificates.filter(status=Certificate.Status.PUBLISHED).count(),
                "certificates_pending": certificates.filter(status=Certificate.Status.DRAFT).count(),
            },
            "individuals": individuals,
            "teams": team_rows,
            "certificates": CertificateSerializer(certificates, many=True).data,
        })


class HackathonCertificateBulkPublishView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        if request.user.role != User.Role.LEAD:
            raise ValidationError("Lead access is required.")
        hackathon = get_object_or_404(Hackathon, pk=pk)
        if hackathon.created_by_id != request.user.id:
            raise ValidationError("You are not authorized to publish certificates for this event.")
        ids = request.data.get("ids")
        if ids is None:
            certificates = Certificate.objects.filter(hackathon=hackathon, status=Certificate.Status.DRAFT)
        else:
            if not isinstance(ids, list):
                raise ValidationError({"ids": "Certificate IDs must be a list."})
            certificates = Certificate.objects.filter(hackathon=hackathon, pk__in=ids, status=Certificate.Status.DRAFT)
        published = 0
        with transaction.atomic():
            for certificate in certificates.select_for_update():
                certificate.status = Certificate.Status.PUBLISHED
                certificate.published_at = timezone.now()
                certificate.save(update_fields=["status", "published_at", "updated_at"])
                CertificateAudit.objects.create(
                    certificate=certificate, actor=request.user, action="published",
                    details={"published_at": certificate.published_at.isoformat(), "bulk": True},
                )
                if certificate.recipient:
                    HackathonNotification.objects.create(
                        recipient=certificate.recipient, hackathon=hackathon,
                        title="Certificate published",
                        message="Your {} for {} is now available in My Certificates.".format(
                            certificate.certificate_type, certificate.event_name
                        ),
                        kind="certificate",
                    )
                published += 1
        return Response({"published": published})


class CertificateDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self, request, pk):
        if request.user.role == User.Role.LEAD:
            return get_object_or_404(Certificate, pk=pk)
        return get_object_or_404(Certificate, pk=pk, recipient=request.user, status=Certificate.Status.PUBLISHED)

    def get(self, request, pk):
        return Response(CertificateSerializer(self.get_object(request, pk)).data)

    def patch(self, request, pk):
        if request.user.role != User.Role.LEAD:
            raise ValidationError("Lead access is required to manage certificates.")
        certificate = get_object_or_404(Certificate, pk=pk)
        if certificate.hackathon and certificate.hackathon.created_by_id != request.user.id:
            raise ValidationError("You are not authorized to manage certificates for this event.")
        if not certificate.hackathon and certificate.created_by_id != request.user.id:
            raise ValidationError("You are not authorized to manage this certificate.")
        requested_status = request.data.get("status")

        if requested_status == Certificate.Status.PUBLISHED:
            if certificate.status == Certificate.Status.REVOKED:
                raise ValidationError({"status": "Revoked certificates cannot be republished."})
            certificate.status = Certificate.Status.PUBLISHED
            certificate.published_at = timezone.now()
            certificate.save(update_fields=["status", "published_at", "updated_at"])
            CertificateAudit.objects.create(
                certificate=certificate,
                actor=request.user,
                action="published",
                details={"published_at": certificate.published_at.isoformat()},
            )
            if certificate.recipient:
                HackathonNotification.objects.create(
                    recipient=certificate.recipient,
                    title="Certificate published",
                    message="Your {} for {} is now available in My Certificates.".format(
                        certificate.certificate_type, certificate.event_name
                    ),
                    kind="certificate",
                )
        elif requested_status == Certificate.Status.REVOKED:
            if certificate.status != Certificate.Status.PUBLISHED:
                raise ValidationError({"status": "Only published certificates can be revoked."})
            certificate.status = Certificate.Status.REVOKED
            certificate.revoked_at = timezone.now()
            certificate.revoked_reason = str(request.data.get("revoked_reason") or "").strip()
            certificate.save(update_fields=["status", "revoked_at", "revoked_reason", "updated_at"])
            CertificateAudit.objects.create(
                certificate=certificate,
                actor=request.user,
                action="revoked",
                details={"reason": certificate.revoked_reason},
            )
        else:
            if certificate.status != Certificate.Status.DRAFT:
                raise ValidationError({"status": "Published certificates cannot be edited directly. Use an approved replacement workflow."})
            serializer = CertificateSerializer(certificate, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            allowed_updates = {key: value for key, value in serializer.validated_data.items()}
            for key, value in allowed_updates.items():
                setattr(certificate, key, value)
            certificate.save()
            CertificateAudit.objects.create(
                certificate=certificate,
                actor=request.user,
                action="edited",
                details={"updated_fields": list(allowed_updates.keys())},
            )
        return Response(CertificateSerializer(certificate).data)


def build_general_certificate_pdf(certificate):
    try:
        from io import BytesIO
        from reportlab.lib.colors import HexColor
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.utils import ImageReader, simpleSplit
        from reportlab.pdfgen import canvas
        from reportlab.pdfbase.pdfmetrics import stringWidth

        buffer = BytesIO()
        page = canvas.Canvas(buffer, pagesize=landscape(A4))
        width, height = landscape(A4)
        navy = HexColor("#102A52")
        deep_navy = HexColor("#071B3A")
        gold = HexColor("#C99A35")
        ivory = HexColor("#FFFEFA")
        template = getattr(certificate, "template", "classic-gold") or "classic-gold"
        page.setFillColor(HexColor("#F8F5EC") if template in ("classic-gold", "achievement", "ivory") else ivory)
        page.rect(0, 0, width, height, fill=1, stroke=0)
        if template == "modern-navy":
            page.setFillColor(navy)
            page.rect(0, 0, 112, height, fill=1, stroke=0)
        elif template == "royal-gold":
            page.setFillColor(HexColor("#2563EB"))
            page.saveState()
            path = page.beginPath()
            path.moveTo(width * .76, 0)
            path.lineTo(width, 0)
            path.lineTo(width, height * .32)
            path.close()
            page.drawPath(path, fill=1, stroke=0)
            page.restoreState()
            page.setStrokeColor(gold)
            page.setLineWidth(1.5)
            page.ellipse(width * .72, -height * .35, width * 1.15, height * .52, fill=0, stroke=1)
        page.setStrokeColor(gold if template != "minimal" else navy)
        page.setLineWidth(1.5 if template != "minimal" else .75)
        page.rect(24, 24, width - 48, height - 48, fill=0, stroke=1)
        page.setStrokeColor(navy)
        page.setLineWidth(.8)
        page.rect(32, 32, width - 64, height - 64, fill=0, stroke=1)
        if template == "achievement":
            page.setStrokeColor(navy)
            page.setLineWidth(7.5)
            page.rect(37, 37, width - 74, height - 74, fill=0, stroke=1)

        logo_path = os.path.join(settings.BASE_DIR.parent, "public", "assets", "sltc-primary-logo.png")
        if os.path.exists(logo_path):
            page.drawImage(ImageReader(logo_path), width / 2 - 42, height - 122, width=84, height=84,
                           preserveAspectRatio=True, mask="auto")

        page.setFillColor(navy)
        page.setFont("Helvetica-Bold", 12)
        page.drawCentredString(width / 2, height - 139, "STUDENT-LED TECH COMMUNITY")
        page.setFont("Helvetica", 9)
        college_lines = simpleSplit(CERTIFICATE_COLLEGE_NAME, "Helvetica", 9, width - 160)
        for line_index, line in enumerate(college_lines[:2]):
            page.drawCentredString(width / 2, height - 154 - (line_index * 11), line)

        page.setFillColor(navy)
        title = str(certificate.title or certificate.certificate_type).upper()
        title_size = 28.5
        title_width = width * .80
        title_lines = simpleSplit(title, "Times-Bold", title_size, title_width)
        while len(title_lines) > 2 and title_size > 12:
            title_size -= 0.5
            title_lines = simpleSplit(title, "Times-Bold", title_size, title_width)
        title_y = height - 230
        page.setFont("Times-Bold", title_size)
        for title_line in title_lines[:2]:
            page.drawCentredString(width / 2, title_y, title_line)
            title_y -= title_size + 5

        page.setFillColor(HexColor("#68758A"))
        page.setFont("Helvetica", 9)
        presented_y = height - 300 + max(0, 2 - len(title_lines)) * (title_size + 5)
        page.drawCentredString(width / 2, presented_y, "This certificate is proudly presented to")

        page.setFillColor(deep_navy)
        name = str(certificate.recipient_name or "")
        name_size = 36
        name_width = width * .64
        name_lines = simpleSplit(name, "Times-Italic", name_size, name_width)
        while (len(name_lines) > 3 or any(stringWidth(line, "Times-Italic", name_size) > name_width for line in name_lines)) and name_size > 12:
            name_size -= 1
            name_lines = simpleSplit(name, "Times-Italic", name_size, name_width)
        page.setFont("Times-Italic", name_size)
        name_y = presented_y - 47
        for name_line in name_lines[:3]:
            page.drawCentredString(width / 2, name_y, name_line)
            name_y -= name_size * 1.12

        description = str(certificate.description or "is hereby recognized for outstanding participation and contribution.")
        event_text = " in {}".format(certificate.event_name) if certificate.event_name else ""
        message = "{}{}.".format(description.rstrip("."), event_text)
        page.setFillColor(HexColor("#68758A"))
        message_size = 9
        message_width = width * .576
        message_lines = simpleSplit(message, "Helvetica", message_size, message_width)
        while len(message_lines) > 4 and message_size > 7:
            message_size -= 0.5
            message_lines = simpleSplit(message, "Helvetica", message_size, message_width)
        y = name_y - 8
        page.setFont("Helvetica", message_size)
        for line in message_lines[:4]:
            page.drawCentredString(width / 2, y, line)
            y -= message_size * 1.4

        if certificate.achievement_statement:
            page.setFillColor(navy)
            page.setFont("Helvetica-Bold", 8.25)
            achievement_lines = simpleSplit(str(certificate.achievement_statement), "Helvetica-Bold", 8.25, width * .576)
            for line in achievement_lines[:2]:
                page.drawCentredString(width / 2, y - 2, line)
                y -= 10

        issue_date = certificate.issue_date or timezone.localtime(certificate.created_at).date()
        event_start = certificate.event_date
        event_end = certificate.completion_date
        if certificate.hackathon_id:
            event_start = timezone.localtime(certificate.hackathon.starts_at).date()
            event_end = timezone.localtime(certificate.hackathon.ends_at).date()
        if event_start and event_end and event_start != event_end:
            event_dates = "{} - {}".format(
                event_start.strftime("%d %B %Y").lstrip("0"),
                event_end.strftime("%d %B %Y").lstrip("0"),
            )
        elif event_start or event_end:
            event_dates = (event_start or event_end).strftime("%d %B %Y").lstrip("0")
        else:
            event_dates = ""
        if event_dates:
            page.setFillColor(navy)
            page.setFont("Helvetica-Bold", 8.25)
            page.drawCentredString(width / 2, y - 3, "Event dates: {}".format(event_dates))

        page.setStrokeColor(gold)
        page.setLineWidth(1)
        page.line(width / 2 - 92, 78, width / 2 + 92, 78)
        page.line(width / 2 - 332, 78, width / 2 - 148, 78)
        page.line(width / 2 + 148, 78, width / 2 + 332, 78)

        for signature_attr, center_offset in (
            ("community_lead_signature", -240),
            ("community_member_signature", 240),
        ):
            signature = getattr(certificate, signature_attr, None)
            if signature:
                try:
                    signature.open("rb")
                    page.drawImage(
                        ImageReader(signature), width / 2 + center_offset - 80, 82,
                        width=160, height=28, preserveAspectRatio=True, anchor="c", mask="auto",
                    )
                finally:
                    signature.close()

        page.setFillColor(navy)
        page.setFont("Times-Italic", 7.5)
        page.drawCentredString(width / 2 - 240, 62, certificate.signatory_name or "Community Lead")
        page.drawCentredString(width / 2 + 240, 62, certificate.second_signatory_name or "Community Member")
        page.setFillColor(HexColor("#68758A"))
        page.setFont("Helvetica", 6.75)
        page.drawCentredString(width / 2 - 240, 49, certificate.signatory_designation or "Community Lead")
        page.drawCentredString(width / 2 + 240, 49, certificate.second_signatory_designation or "Community Member")

        page.setFillColor(navy)
        page.setFont("Helvetica-Bold", 8)
        detail_y = 68
        if certificate.team_id:
            page.drawCentredString(width / 2, detail_y, "Team ID: {}".format(certificate.team_id))
            detail_y -= 11
        page.drawCentredString(width / 2, detail_y, certificate.certificate_id)
        detail_y -= 11
        page.setFillColor(HexColor("#68758A"))
        page.setFont("Helvetica", 7)
        page.drawCentredString(width / 2, detail_y, "Issue date: {}".format(
            issue_date.strftime("%d %B %Y").lstrip("0")
        ))

        page.showPage()
        page.save()
        return buffer.getvalue()
    except ImportError as pdf_error:
        raise RuntimeError("ReportLab is required to generate certificate PDFs.") from pdf_error


class CertificateDownloadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        if request.user.role == User.Role.LEAD:
            certificate = get_object_or_404(Certificate, pk=pk)
            if certificate.hackathon and certificate.hackathon.created_by_id != request.user.id:
                raise Http404
            if not certificate.hackathon and certificate.created_by_id != request.user.id:
                raise Http404
        else:
            certificate = get_object_or_404(
                Certificate.objects.select_related("hackathon", "team"),
                pk=pk,
                recipient=request.user,
                status=Certificate.Status.PUBLISHED,
            )
        response = HttpResponse(build_general_certificate_pdf(certificate), content_type="application/pdf")
        response["Content-Disposition"] = 'attachment; filename="{}.pdf"'.format(certificate.certificate_id)
        return response


class CertificateVerificationView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request, certificate_id):
        certificate = Certificate.objects.filter(certificate_id=certificate_id).first()
        if not certificate or certificate.status != Certificate.Status.PUBLISHED:
            return Response({
                "certificate_id": certificate_id,
                "verified": False,
                "status": "invalid",
            })
        return Response({
            "certificate_id": certificate.certificate_id,
            "recipient_name": certificate.recipient_name,
            "certificate_title": certificate.title,
            "event_name": certificate.event_name,
            "issue_date": certificate.issue_date,
            "organization": "Student-Led Tech Community (SLTC)",
            "verified": True,
            "status": "published",
        })


class HackathonCertificateListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        hackathon = get_object_or_404(Hackathon, pk=pk)
        if request.user.role == User.Role.LEAD:
            if hackathon.created_by_id != request.user.id:
                raise Http404
            legacy_certificates = HackathonCertificate.objects.filter(
                registration__hackathon=hackathon
            ).select_related("registration__hackathon")
            unified_certificates = Certificate.objects.filter(hackathon=hackathon).exclude(
                status=Certificate.Status.REVOKED
            )
        else:
            if request.user.role != User.Role.STUDENT:
                raise Http404
            legacy_certificates = HackathonCertificate.objects.filter(
                registration__hackathon=hackathon, registration__user=request.user
            ).select_related("registration__hackathon")
            unified_certificates = Certificate.objects.filter(
                hackathon=hackathon,
                recipient=request.user,
                status=Certificate.Status.PUBLISHED,
            )

        results = []
        certificate_ids = set()
        for certificate in unified_certificates:
            results.append({
                "id": certificate.pk,
                "certificate_id": certificate.certificate_id,
                "category": certificate.certificate_type,
                "hackathon": certificate.event_name,
                "team_name": certificate.team_name,
                "issued_at": certificate.published_at or certificate.created_at,
                "download_url": "/api/general-certificates/{}/download/".format(certificate.pk),
            })
            certificate_ids.add(certificate.certificate_id)
        for certificate in legacy_certificates:
            if certificate.certificate_id in certificate_ids:
                continue
            results.append({
                "id": certificate.pk,
                "certificate_id": certificate.certificate_id,
                "category": certificate.category,
                "hackathon": hackathon.title,
                "team_name": certificate.registration.team_name,
                "issued_at": certificate.issued_at,
                "download_url": "/api/certificates/{}/download/".format(certificate.pk),
            })
        results.sort(key=lambda item: item["issued_at"], reverse=True)
        return Response(results)

    def post(self, request, pk):
        if request.user.role != User.Role.LEAD:
            raise ValidationError("Lead access is required to issue certificates.")
        hackathon = get_object_or_404(Hackathon, pk=pk)
        if hackathon.created_by_id != request.user.id:
            raise Http404
        serializer = CertificateIssueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        registration = get_object_or_404(
            HackathonRegistration, pk=serializer.validated_data["registration_id"], hackathon=hackathon
        )
        certificate, created = HackathonCertificate.objects.get_or_create(
            registration=registration, category=serializer.validated_data["category"],
            defaults={
                "certificate_id": "SLTC-{}-{}".format(hackathon.pk, secrets.token_hex(6).upper()),
                "issued_by": request.user,
            },
        )
        if created:
            HackathonAuditLog.objects.create(
                actor=request.user, hackathon=hackathon, action="certificate_issued",
                details={"certificate_id": certificate.certificate_id, "registration_id": registration.pk},
            )
            HackathonNotification.objects.create(
                recipient=registration.user, hackathon=hackathon,
                title="Your certificate is ready",
                message="Your {} certificate for {} is available.".format(certificate.category, hackathon.title),
                kind="certificate",
            )
        return Response(HackathonCertificateSerializer(certificate).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class HackathonNotificationListView(generics.ListAPIView):
    serializer_class = HackathonNotificationSerializer
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def get_queryset(self):
        return HackathonNotification.objects.filter(recipient=self.request.user)


class HackathonNotificationReadView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request, pk):
        notification = get_object_or_404(HackathonNotification, pk=pk, recipient=request.user)
        notification.is_read = True
        notification.save(update_fields=["is_read"])
        return Response(HackathonNotificationSerializer(notification).data)


class HackathonSubmissionFileUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request, pk):
        submission = get_object_or_404(
            HackathonSubmission.objects.select_related("registration__team", "registration__hackathon"), pk=pk
        )
        registration = submission.registration
        if registration.user_id != request.user.id:
            raise ValidationError("Only the registered team leader can add submission files.")
        if registration.team_id and registration.team.leader_id != request.user.id:
            raise ValidationError("Only the team leader can add submission files.")
        uploaded = request.FILES.get("file")
        if not uploaded:
            raise ValidationError({"file": "Choose a file to upload."})
        hackathon = registration.hackathon
        round_config = next((r for r in hackathon.rounds if r.get("name") == submission.round_name), {})
        now = timezone.now()
        round_start = parse_datetime(round_config["starts_at"]) if round_config.get("starts_at") else None
        deadline_value = round_config.get("submission_deadline") or round_config.get("ends_at")
        deadline = parse_datetime(deadline_value) if deadline_value else hackathon.ends_at
        if round_start and now < round_start:
            raise ValidationError({"detail": "This submission round has not started yet."})
        if deadline and now > deadline and not submission.is_resubmission_enabled:
            raise ValidationError({"detail": "The submission deadline for this round has passed."})
        if round_config.get("editable_until_deadline") is False and submission.files.exists():
            raise ValidationError({"detail": "This round does not allow additional files after the first upload."})
        extension = os.path.splitext(uploaded.name)[1].lower()
        safe_extensions = {
            ".pdf", ".zip", ".7z", ".tar", ".gz", ".png", ".jpg", ".jpeg", ".webp",
            ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx",
            ".txt", ".md", ".ipynb", ".py", ".js", ".ts", ".tsx", ".jsx", ".html",
            ".css", ".json", ".csv", ".mp4", ".mov",
        }
        configured_fields = round_config.get("submission_fields", [])
        field_key = request.data.get("field_key", "")
        file_field = next((field for field in configured_fields if field.get("key") == field_key and field.get("type") == "file"), None)
        if configured_fields and not file_field:
            raise ValidationError({"field_key": "Choose a configured file field for this round."})
        file_limit = int(file_field.get("max_files", 1)) if file_field else 5
        if submission.files.filter(field_key=field_key).count() >= file_limit:
            raise ValidationError("The configured file limit for this submission field has been reached.")
        max_size = min(int((file_field or {}).get("max_upload_mb", round_config.get("max_upload_mb", 10))), 10) * 1024 * 1024
        allowed = {item.lower() for item in (file_field or {}).get("allowed_file_types", [])} or {item.lower() for item in round_config.get("allowed_file_types", [])} or safe_extensions
        if extension not in safe_extensions or extension not in allowed:
            raise ValidationError({"file": "This file type is not allowed for the selected round."})
        if uploaded.size <= 0 or uploaded.size > max_size:
            raise ValidationError({"file": "File must be non-empty and no larger than {} MB.".format(max_size // (1024 * 1024))})
        item = SubmissionFile.objects.create(
            submission=submission, file=uploaded,
            original_name=os.path.basename(uploaded.name)[:255], uploaded_by=request.user, field_key=field_key,
        )
        return Response({
            "id": item.pk, "name": item.original_name,
            "download_url": "/api/submission-files/{}/download/".format(item.pk),
        }, status=status.HTTP_201_CREATED)


class HackathonSubmissionFileDownloadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        item = get_object_or_404(
            SubmissionFile.objects.select_related(
                "submission__registration__team", "submission__registration__user"
            ), pk=pk
        )
        registration = item.submission.registration
        is_lead = request.user.role == User.Role.LEAD
        is_member = (
            registration.user_id == request.user.id
            or (registration.team_id and TeamMembership.objects.filter(
                team_id=registration.team_id, user=request.user
            ).exists())
        )
        if not (is_lead or is_member):
            raise Http404
        if not item.file:
            raise Http404
        try:
            item.file.open("rb")
        except (FileNotFoundError, OSError):
            raise Http404
        content_type = mimetypes.guess_type(item.original_name)[0] or "application/octet-stream"
        return FileResponse(item.file, as_attachment=True, filename=item.original_name, content_type=content_type)


def build_certificate_pdf(certificate):
    registration = certificate.registration
    hackathon = registration.hackathon
    from types import SimpleNamespace

    issued_at = timezone.localtime(certificate.issued_at)
    return build_general_certificate_pdf(SimpleNamespace(
        title="Certificate of {}".format(certificate.category),
        certificate_type=certificate.category,
        recipient_name=registration.user.full_name,
        description="is hereby recognized for outstanding participation and contribution",
        event_name=hackathon.title,
        achievement_statement="",
        issue_date=issued_at.date(),
        created_at=issued_at,
        event_date=timezone.localtime(hackathon.starts_at).date(),
        completion_date=timezone.localtime(hackathon.ends_at).date(),
        hackathon_id=hackathon.id,
        hackathon=hackathon,
        team_id=registration.team_id,
        team_name=registration.team_name,
        certificate_id=certificate.certificate_id,
        signatory_name="Community Lead",
        signatory_designation="Community Lead",
        second_signatory_name="Community Member",
        second_signatory_designation="Community Member",
    ))


class HackathonCertificateDownloadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        certificate = get_object_or_404(
            HackathonCertificate.objects.select_related("registration__user", "registration__hackathon"), pk=pk
        )
        if request.user.role == User.Role.LEAD:
            if certificate.registration.hackathon.created_by_id != request.user.id:
                raise Http404
        elif certificate.registration.user_id != request.user.id:
            raise Http404
        response = HttpResponse(build_certificate_pdf(certificate), content_type="application/pdf")
        response["Content-Disposition"] = 'attachment; filename="{}.pdf"'.format(certificate.certificate_id)
        return response


class HackathonSubmitView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request, pk):
        registration = get_object_or_404(
            HackathonRegistration,
            hackathon_id=pk,
            user=request.user,
        )
        if registration.team_id and registration.team.leader_id != request.user.id:
            raise ValidationError("Only the team leader can submit work for this team.")
        if registration.team_id:
            team_size = registration.team.memberships.count()
            solo_allowed = registration.hackathon.allow_solo and team_size == 1
            if not solo_allowed and team_size < registration.hackathon.min_team_size:
                raise ValidationError("Your team must meet the minimum size before submitting.")
        serializer = HackathonSubmissionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        hackathon = registration.hackathon
        round_config = next(
            (item for item in hackathon.rounds if item["name"] == data["round_name"]),
            None,
        )
        if hackathon.rounds and round_config is None:
            raise ValidationError({"round_name": "Select a configured hackathon round."})
        if not hackathon.rounds and data["round_name"] != "Final submission":
            raise ValidationError({"round_name": "Use the Final submission round for this hackathon."})
        existing = HackathonSubmission.objects.filter(registration=registration, round_name=data["round_name"]).first()

        raw_submission_data = request.data.get("submission_data", "{}")
        try:
            submission_data = json.loads(raw_submission_data) if isinstance(raw_submission_data, str) else raw_submission_data
        except (TypeError, ValueError):
            raise ValidationError({"submission_data": "Provide valid field data."})
        if not isinstance(submission_data, dict):
            raise ValidationError({"submission_data": "Provide field data as an object."})
        configured_fields = (round_config or {}).get("submission_fields", [])
        files_by_key = {}
        if configured_fields:
            allowed_keys = {field.get("key") for field in configured_fields}
            unexpected = set(submission_data) - allowed_keys
            if unexpected:
                raise ValidationError({"submission_data": "This round does not accept one or more submitted fields."})
            for field in configured_fields:
                key, kind = field.get("key"), field.get("type", "text")
                value = submission_data.get(key, "")
                uploaded_files = request.FILES.getlist("file:{}".format(key))
                if kind == "file":
                    if len(uploaded_files) > int(field.get("max_files", 1)):
                        raise ValidationError({key: "Too many files for this field."})
                    if existing and existing.files.filter(field_key=key).count() + len(uploaded_files) > int(field.get("max_files", 1)):
                        raise ValidationError({key: "The configured file limit for this field has been reached."})
                    if field.get("required") and not uploaded_files and not (existing and existing.files.filter(field_key=key).exists()):
                        raise ValidationError({key: "This file is required."})
                    allowed_exts = {ext.lower() for ext in field.get("allowed_file_types", [])}
                    for uploaded_file in uploaded_files:
                        extension = os.path.splitext(uploaded_file.name)[1].lower()
                        if not allowed_exts or extension not in allowed_exts:
                            raise ValidationError({key: "Choose an allowed file type for this field."})
                        if uploaded_file.size <= 0 or uploaded_file.size > int(field.get("max_upload_mb", 10)) * 1024 * 1024:
                            raise ValidationError({key: "File is empty or exceeds this field's size limit."})
                    files_by_key[key] = uploaded_files
                else:
                    value = str(value or "").strip()
                    if field.get("required") and not value:
                        raise ValidationError({key: "This field is required."})
                    if kind == "url" and value:
                        try:
                            serializers.URLField().run_validation(value)
                        except ValidationError:
                            raise ValidationError({key: "Enter a valid URL including https://."})
                    if kind == "text" and len(value) > int(field.get("max_length", 2000)):
                        raise ValidationError({key: "This response is too long."})
                    submission_data[key] = value
            if not any(submission_data.values()) and not any(files_by_key.values()):
                raise ValidationError({"submission_data": "Complete at least one configured submission field."})
        else:
            # Compatibility for rounds saved before configurable fields existed.
            data["project_description"] = data.get("project_description") or submission_data.get("project_description", "")
            data["submission_url"] = data.get("submission_url") or submission_data.get("project_link", "")
            data["submission_notes"] = data.get("submission_notes") or submission_data.get("submission_notes", "")
            if not data.get("submission_url") and not data.get("project_description") and not data.get("submission_notes") and not request.FILES:
                raise ValidationError("Add a project description, notes, URL, or file.")

        now = timezone.now()
        if round_config:
            round_start = parse_datetime(round_config["starts_at"])
            deadline = (
                parse_datetime(round_config.get("submission_deadline"))
                if round_config.get("submission_deadline")
                else parse_datetime(round_config["ends_at"])
            )
        else:
            round_start = hackathon.starts_at
            deadline = hackathon.ends_at
        if round_start and now < round_start:
            raise ValidationError({"detail": "This submission round has not started yet."})
        if deadline and now > deadline and not (existing and existing.is_resubmission_enabled):
            raise ValidationError({"detail": "The submission deadline for this round has passed."})
        if existing and round_config and round_config.get("editable_until_deadline") is False:
            raise ValidationError({"detail": "This round does not allow editing after the first submission."})

        submission, created = HackathonSubmission.objects.update_or_create(
            registration=registration,
            round_name=data["round_name"],
            defaults={
                "submission_url": data.get("submission_url", ""),
                "submission_notes": data.get("submission_notes", ""),
                "project_description": data.get("project_description", ""),
                "submission_data": submission_data,
                "evaluation_status": HackathonSubmission.EvaluationStatus.PENDING,
                "evaluation_notes": "",
                "evaluation_score": None,
                "score_breakdown": {},
            },
        )
        for field_key, uploads in files_by_key.items():
            for uploaded in uploads:
                SubmissionFile.objects.create(
                    submission=submission, file=uploaded, field_key=field_key,
                    original_name=os.path.basename(uploaded.name)[:255], uploaded_by=request.user,
                )
        return Response(
            HackathonSubmissionSerializer(submission).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class HackathonRegistrationListView(generics.ListAPIView):
    serializer_class = HackathonRegistrationSerializer
    permission_classes = [permissions.IsAuthenticated, IsLead]
    queryset = HackathonRegistration.objects.select_related("user", "hackathon")


class HackathonSubmissionListView(generics.ListAPIView):
    serializer_class = HackathonSubmissionSerializer
    permission_classes = [permissions.IsAuthenticated, IsLead]

    def get_queryset(self):
        return HackathonSubmission.objects.select_related(
            "registration__user", "registration__hackathon"
        )


class HackathonReviewView(generics.UpdateAPIView):
    serializer_class = HackathonSubmissionReviewSerializer
    permission_classes = [permissions.IsAuthenticated, IsLead]
    queryset = HackathonSubmission.objects.all()
    http_method_names = ["patch", "options"]

    def perform_update(self, serializer):
        was_reopened = serializer.instance.is_resubmission_enabled
        submission = serializer.save(evaluated_by=self.request.user)
        EvaluationHistory.objects.create(
            submission=submission, evaluator=self.request.user,
            status=submission.evaluation_status, score=submission.evaluation_score,
            score_breakdown=submission.score_breakdown, notes=submission.evaluation_notes,
        )
        HackathonAuditLog.objects.create(
            actor=self.request.user, hackathon=submission.registration.hackathon,
            action="submission_evaluated",
            details={"submission_id": submission.pk, "evaluation_status": submission.evaluation_status,
                     "score": submission.evaluation_score},
        )
        HackathonNotification.objects.create(
            recipient=submission.registration.user,
            hackathon=submission.registration.hackathon,
            title="Your submission was reviewed",
            message="A lead updated the status of your {} submission.".format(submission.round_name),
            kind="submission",
        )
        if was_reopened != submission.is_resubmission_enabled:
            registration = submission.registration
            recipient_ids = (
                registration.team.memberships.values_list("user_id", flat=True)
                if registration.team_id
                else [registration.user_id]
            )
            title = "{} {}".format(
                submission.round_name,
                "reopened for resubmission" if submission.is_resubmission_enabled else "resubmission window closed",
            )
            message = (
                "The {} resubmission window for {} has been opened by a lead."
                if submission.is_resubmission_enabled
                else "The {} resubmission window for {} has been closed by a lead."
            ).format(submission.round_name, registration.hackathon.title)
            for recipient_id in recipient_ids:
                if not HackathonNotification.objects.filter(
                    recipient_id=recipient_id, hackathon=registration.hackathon,
                    title=title, message=message,
                ).exists():
                    HackathonNotification.objects.create(
                        recipient_id=recipient_id, hackathon=registration.hackathon,
                        title=title, message=message, kind="schedule",
                    )


class MentoringSessionListCreateView(LeadWriteListCreateView):
    queryset = MentoringSession.objects.all()
    model = MentoringSession
    serializer_class = MentoringSessionSerializer


class MentoringSessionDetailView(LeadWriteDetailView):
    queryset = MentoringSession.objects.all()
    model = MentoringSession
    serializer_class = MentoringSessionSerializer


class MentoringRegisterView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def post(self, request, pk):
        session = get_object_or_404(MentoringSession, pk=pk, is_published=True)
        if session.starts_at <= timezone.now():
            raise ValidationError({"detail": "Registration for this session has closed."})
        registration, created = MentoringRegistration.objects.get_or_create(
            user=request.user, session=session
        )
        return Response(
            MentoringRegistrationSerializer(registration).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class MentoringRegistrationListView(generics.ListAPIView):
    serializer_class = MentoringRegistrationSerializer
    permission_classes = [permissions.IsAuthenticated, IsLead]
    queryset = MentoringRegistration.objects.select_related("user", "session")


class AnnouncementListCreateView(generics.ListCreateAPIView):
    serializer_class = AnnouncementSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_permissions(self):
        if self.request.method == "POST":
            return [permissions.IsAuthenticated(), IsLead()]
        return super().get_permissions()

    def get_queryset(self):
        queryset = Announcement.objects.all()
        if self.request.user.role != User.Role.LEAD:
            queryset = queryset.filter(is_published=True).filter(
                Q(hackathon__isnull=True) | Q(hackathon__registrations__user=self.request.user)
            ).distinct()
        return queryset

    def perform_create(self, serializer):
        announcement = serializer.save(created_by=self.request.user)
        if announcement.is_published:
            if announcement.hackathon_id:
                user_ids = HackathonRegistration.objects.filter(
                    hackathon=announcement.hackathon
                ).values_list("user_id", flat=True).distinct()
                recipients = User.objects.filter(id__in=user_ids)
            else:
                recipients = User.objects.filter(role=User.Role.STUDENT)
            HackathonNotification.objects.bulk_create([
                HackathonNotification(
                    recipient=recipient, hackathon=announcement.hackathon,
                    title=announcement.title, message=announcement.body, kind="announcement",
                ) for recipient in recipients
            ])


class AnnouncementDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = AnnouncementSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_permissions(self):
        if self.request.method not in permissions.SAFE_METHODS:
            return [permissions.IsAuthenticated(), IsLead()]
        return super().get_permissions()

    def get_queryset(self):
        queryset = Announcement.objects.all()
        if self.request.user.role != User.Role.LEAD:
            queryset = queryset.filter(is_published=True).filter(
                Q(hackathon__isnull=True) | Q(hackathon__registrations__user=self.request.user)
            ).distinct()
        return queryset

    def perform_update(self, serializer):
        was_published = serializer.instance.is_published
        announcement = serializer.save()
        if not was_published and announcement.is_published:
            if announcement.hackathon_id:
                recipient_ids = HackathonRegistration.objects.filter(
                    hackathon=announcement.hackathon
                ).values_list("user_id", flat=True).distinct()
                recipients = User.objects.filter(id__in=recipient_ids)
            else:
                recipients = User.objects.filter(role=User.Role.STUDENT)
            HackathonNotification.objects.bulk_create([
                HackathonNotification(
                    recipient=recipient, hackathon=announcement.hackathon,
                    title=announcement.title, message=announcement.body, kind="announcement",
                ) for recipient in recipients
            ])


class StudentListView(generics.ListAPIView):
    serializer_class = PublicUserSerializer
    permission_classes = [permissions.IsAuthenticated, IsLead]

    def get_queryset(self):
        queryset = User.objects.filter(role=User.Role.STUDENT).order_by("full_name")
        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(full_name__icontains=search)
                | Q(username__icontains=search)
                | Q(email__icontains=search)
            )
        return queryset


class StudentDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLead]

    def get(self, request, pk):
        student = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)
        return Response(
            {
                "user": PublicUserSerializer(student).data,
                "courses": EnrollmentSerializer(
                    Enrollment.objects.filter(user=student).select_related("course", "user"),
                    many=True,
                ).data,
                "bootcamps": BootcampRegistrationSerializer(
                    BootcampRegistration.objects.filter(user=student).select_related(
                        "bootcamp", "user"
                    ),
                    many=True,
                ).data,
                "hackathons": HackathonRegistrationSerializer(
                    HackathonRegistration.objects.filter(user=student).select_related(
                        "hackathon", "user"
                    ),
                    many=True,
                ).data,
                "mentoring": MentoringRegistrationSerializer(
                    MentoringRegistration.objects.filter(user=student).select_related(
                        "session", "user"
                    ),
                    many=True,
                ).data,
            }
        )


class ActivityView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsStudent]

    def get(self, request):
        return Response(
            {
                "courses": EnrollmentSerializer(
                    Enrollment.objects.filter(user=request.user).select_related("course"),
                    many=True,
                ).data,
                "bootcamps": BootcampRegistrationSerializer(
                    BootcampRegistration.objects.filter(user=request.user).select_related("bootcamp"),
                    many=True,
                ).data,
                "hackathons": HackathonRegistrationSerializer(
                    HackathonRegistration.objects.filter(user=request.user).select_related(
                        "hackathon", "user"
                    ),
                    many=True,
                ).data,
                "mentoring": MentoringRegistrationSerializer(
                    MentoringRegistration.objects.filter(user=request.user).select_related("session"),
                    many=True,
                ).data,
            }
        )


class AnalyticsView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLead]

    def get(self, request):
        now = timezone.now()
        registrations_by_month = HackathonRegistration.objects.filter(
            registered_at__gte=now - timedelta(days=180)
        ).annotate(month=TruncMonth("registered_at")).values("month").annotate(
            total=Count("id")
        ).order_by("month")
        domain_rows = Hackathon.objects.filter(is_published=True).values("theme").annotate(
            registrations=Count("registrations")
        ).order_by("-registrations", "theme")
        submission_statuses = HackathonSubmission.objects.values("evaluation_status").annotate(
            total=Count("id")
        ).order_by("evaluation_status")
        return Response(
            {
                "students": User.objects.filter(role=User.Role.STUDENT).count(),
                "courses": Course.objects.filter(is_published=True).annotate(
                    enrollment_count=Count("enrollments")
                ).aggregate(total=Count("enrollments"))["total"] or 0,
                "bootcamp_registrations": BootcampRegistration.objects.count(),
                "hackathon_registrations": HackathonRegistration.objects.count(),
                "hackathon_submissions": HackathonSubmission.objects.count(),
                "hackathons_total": Hackathon.objects.count(),
                "hackathons_active": Hackathon.objects.filter(is_published=True, starts_at__lte=now, ends_at__gte=now).count(),
                "hackathons_upcoming": Hackathon.objects.filter(is_published=True, starts_at__gt=now).count(),
                "hackathon_teams": Team.objects.count(),
                "pending_hackathon_reviews": HackathonSubmission.objects.filter(
                    evaluation_status__in=["pending", "under_review"]
                ).count(),
                "published_hackathon_results": Hackathon.objects.filter(results_published=True).count(),
                "registrations_by_month": [
                    {"month": item["month"].strftime("%b %Y"), "total": item["total"]}
                    for item in registrations_by_month
                ],
                "hackathon_participation_by_domain": [
                    {"domain": item["theme"] or "Uncategorized", "registrations": item["registrations"]}
                    for item in domain_rows
                ],
                "hackathon_submission_statuses": list(submission_statuses),
            }
        )
