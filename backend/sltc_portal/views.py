import re
import base64
import hashlib
import json
import mimetypes
import os
import secrets
import logging
from collections import Counter
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.db import transaction
from django.db.models import Count, Q, Sum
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

from .certificate_templates import design_choice
from .certificate_render import freeze_design
from .certificate_signatories import attach_signatories, legacy_fields, parse_signatories, pdf_signatories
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
from . import hackathon_registration as hreg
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
    EnrollmentSerializer,
    HackathonRegistrationCreateSerializer,
    HackathonRegistrationSerializer,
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


def reopen_course_completion(certificate):
    """A course certificate is what marks a learner "completed" (see CourseCertificateListView).
    When it is revoked or a draft is deleted, the learner goes back to "ongoing" unless another
    certificate for the same course still stands. Call this after the certificate has been revoked,
    or just before a draft is deleted."""
    if not certificate.course_id or not certificate.recipient_id:
        return False
    still_certified = Certificate.objects.filter(
        course_id=certificate.course_id, recipient_id=certificate.recipient_id
    ).exclude(status=Certificate.Status.REVOKED).exclude(pk=certificate.pk).exists()
    if still_certified:
        return False
    enrollment = Enrollment.objects.filter(
        course_id=certificate.course_id, user_id=certificate.recipient_id, status=Enrollment.Status.COMPLETED
    ).first()
    if not enrollment:
        return False
    enrollment.status = Enrollment.Status.ONGOING
    enrollment.save(update_fields=["status"])
    return True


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


class BootcampListCreateView(LeadWriteListCreateView):
    queryset = Bootcamp.objects.all()
    model = Bootcamp
    serializer_class = BootcampSerializer


class BootcampDetailView(LeadWriteDetailView):
    """Read, edit or delete a bootcamp. Edits keep registrations, attendance and certificates.

    Changes that would rewrite what already happened are refused: lowering capacity below
    the approved participants, moving the dates of a finished bootcamp, unpublishing a
    bootcamp people have registered for, and deleting one with registrations.
    """

    queryset = Bootcamp.objects.all()
    model = Bootcamp
    serializer_class = BootcampSerializer

    def perform_update(self, serializer):
        bootcamp = serializer.instance
        data = serializer.validated_data
        registrations = bootcamp.registrations.exclude(status=BootcampRegistration.Status.REJECTED)
        approved = registrations.filter(status=BootcampRegistration.Status.APPROVED).count()
        if data.get("max_participants") and data["max_participants"] < approved:
            raise ValidationError({
                "max_participants": "{} participants are already approved; capacity cannot go below that.".format(approved)
            })
        now = timezone.now()
        if bootcamp.ends_at and bootcamp.ends_at < now:
            for field in ("starts_at", "ends_at"):
                if field in data and data[field] != getattr(bootcamp, field):
                    raise ValidationError({field: "This bootcamp has finished, so its dates can no longer change."})
        if data.get("is_published") is False and bootcamp.is_published and registrations.exists():
            raise ValidationError({"is_published": "Students have registered for this bootcamp, so it stays published."})
        # Uploaded poster files are kept on disk when a poster is replaced or removed.
        remove_banner = str(self.request.data.get("remove_banner", "")).lower() in ("1", "true", "yes")
        if remove_banner and "banner" not in data:
            serializer.save(banner=None)
        else:
            serializer.save()

    def perform_destroy(self, instance):
        if instance.registrations.exists():
            raise ValidationError({"detail": "Students have registered for this bootcamp, so it cannot be deleted."})
        instance.delete()


class BootcampBannerView(APIView):
    """The bootcamp poster, for leads and, once published, for signed-in students."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        bootcamp = get_object_or_404(Bootcamp, pk=pk)
        if request.user.role != User.Role.LEAD and not bootcamp.is_published:
            raise Http404
        if not bootcamp.banner:
            raise Http404
        try:
            bootcamp.banner.open("rb")
        except (FileNotFoundError, OSError):
            raise Http404
        filename = os.path.basename(bootcamp.banner.name)
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        response = FileResponse(bootcamp.banner, as_attachment=False, filename=filename, content_type=content_type)
        response["Cache-Control"] = "private, max-age=3600"
        return response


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
        # certificate_eligible is not settable here: bootcamp certificate eligibility comes
        # from verified session attendance (attendance_views.certificate_eligibility).
        allowed = {"status", "attendance_status", "participation_status", "remarks"}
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
        if payload.get("status") and payload["status"] not in BootcampRegistration.Status.values:
            raise ValidationError({"status": "Choose a valid registration status."})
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
            raise PermissionDenied("Only students can submit bootcamp feedback.")
        try:
            bootcamp_id = serializers.IntegerField(min_value=1).run_validation(request.data.get("bootcamp"))
        except ValidationError:
            raise ValidationError({"detail": "Select a valid bootcamp."})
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
        rating_field = serializers.IntegerField(min_value=1, max_value=5)
        try:
            ratings = [
                rating_field.run_validation(request.data.get(key))
                for key in ("overall_rating", "content_rating", "instructor_rating", "organization_rating")
            ]
        except ValidationError:
            raise ValidationError({"detail": "All ratings must be whole numbers between 1 and 5."})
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
                participation_type="team" if locked_hackathon.allow_teams else "solo",
                selected_domain=selected_domains[0] if selected_domains else None,
            )
            if hackathon.allow_teams:
                TeamInvitation.objects.create(
                    team=team, code_digest=hashlib.sha256(code.encode("utf-8")).hexdigest(),
                    created_by=request.user, expires_at=timezone.now() + timedelta(days=14),
                )
            registration = hreg.add_member(team, request.user, hreg.resolve_participant(request.user, request.data.get("participant")))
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
        ).prefetch_related("memberships__user", "registrations__submissions__files", "invitations").select_related("leader", "payment")
        if request.user.role == User.Role.STUDENT:
            teams = teams.filter(memberships__user=request.user)
        elif request.user.role != User.Role.LEAD:
            raise ValidationError("Your account cannot view hackathon teams.")
        return Response(TeamSerializer(teams.distinct(), many=True, context={"request": request}).data)

    def post(self, request, pk):
        """Register: a solo entry, or a new team (the creator leads it) with optional email invitations."""
        if request.user.role != User.Role.STUDENT:
            raise ValidationError("Only students can create participation teams.")
        hackathon = get_object_or_404(Hackathon, pk=pk, is_published=True)
        if not hackathon.allow_teams and not hackathon.allow_solo:
            raise ValidationError({"detail": "This hackathon is not accepting registrations."})
        if not hackathon.registration_open():
            raise ValidationError({"detail": "Registration for this hackathon is closed."})
        participation = request.data.get("participation_type") or ("team" if hackathon.allow_teams else "solo")
        if participation not in ("solo", "team"):
            raise ValidationError({"participation_type": "Choose solo or team participation."})
        if participation == "solo" and not hackathon.allow_solo:
            raise ValidationError({"participation_type": "This hackathon only accepts teams."})
        if participation == "team" and not hackathon.allow_teams:
            raise ValidationError({"participation_type": "This hackathon only accepts solo participants."})
        details = hreg.resolve_participant(request.user, request.data.get("participant"))
        data = dict(request.data.items()) if hasattr(request.data, "items") else {}
        if participation == "solo" and not str(data.get("name") or "").strip():
            data["name"] = "{} (solo)".format(details["full_name"])[:120]
        serializer = TeamCreateSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        invite_emails = hreg.normalise_emails(request.data.get("invite_emails") or []) if participation == "team" else []
        selected_domains = validate_selected_domains(
            hackathon, serializer.validated_data["selected_domain_ids"]
        )
        if HackathonRegistration.objects.filter(hackathon=hackathon, user=request.user).exists():
            raise ValidationError({"detail": "You already belong to a team for this hackathon."})
        name = serializer.validated_data["name"].strip()
        if participation == "solo":
            # solo entry names are generated; keep them unique when two participants share a name
            base, suffix = name, 2
            while Team.objects.filter(hackathon=hackathon, name__iexact=name).exists():
                name = "{} {}".format(base, suffix)[:120]
                suffix += 1
        elif Team.objects.filter(hackathon=hackathon, name__iexact=name).exists():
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
            if Team.objects.filter(hackathon=locked_hackathon, name__iexact=name).exists():
                raise ValidationError({"name": "That team name is already in use for this hackathon."})
            if locked_hackathon.registration_limit and Team.objects.filter(
                hackathon=locked_hackathon
            ).count() >= locked_hackathon.registration_limit:
                raise ValidationError({"detail": "This hackathon has reached its registration limit."})
            team = Team.objects.create(
                hackathon=locked_hackathon, name=name, leader=request.user, participation_type=participation,
                selected_domain=selected_domains[0] if selected_domains else None,
            )
            if participation == "team":
                # the shareable one-time code the portal already offered
                TeamInvitation.objects.create(
                    team=team, code_digest=hashlib.sha256(code.encode("utf-8")).hexdigest(),
                    created_by=request.user, expires_at=timezone.now() + timedelta(days=14),
                )
            registration = hreg.add_member(team, request.user, details)
            registration.selected_domains.set(selected_domains)
            created = hreg.create_email_invitations(team, invite_emails, request.user)
            if not locked_hackathon.registration_fee_enabled:
                HackathonNotification.objects.create(
                    recipient=request.user, hackathon=hackathon,
                    title="Hackathon registration confirmed",
                    message="Your {} {} is registered for {}.".format("solo entry" if participation == "solo" else "team", team.name, hackathon.title),
                    kind="registration",
                )
        results = hreg.send_all(created)
        data = TeamSerializer(team, context={"request": request}).data
        if participation == "team":
            data["invite_code"] = code
        data["invitations_sent"] = [email for email, ok in results.items() if ok]
        data["invitations_failed"] = [email for email, ok in results.items() if not ok]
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
            if team.participation_type == Team.ParticipationType.SOLO:
                raise ValidationError("Solo entries cannot invite teammates.")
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
        details = hreg.resolve_participant(request.user, request.data.get("participant"))
        with transaction.atomic():
            _invitation, preview_team = hreg.find_invitation(serializer.validated_data["invite_code"])
            if preview_team is None:
                raise ValidationError({"invite_code": "This team invitation is invalid or expired."})
            # lock the hackathon, then the team, then the invitation (so two people cannot take the last place)
            team = hreg.locked_team(preview_team.pk)
            invitation, _ = hreg.find_invitation(serializer.validated_data["invite_code"], lock=True)
            if invitation is not None and invitation.team_id != team.pk:
                raise ValidationError({"invite_code": "This team invitation is invalid or expired."})
            hackathon = team.hackathon
            problem = hreg.join_problem(request.user, invitation, team)
            if problem:
                raise ValidationError({"invite_code": problem})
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
            registration = hreg.add_member(team, request.user, details, invitation)
            registration.selected_domains.set(selected_domains)
            HackathonNotification.objects.create(
                recipient=request.user, hackathon=hackathon, title="You joined a hackathon team",
                message="You are now a member of {}.".format(team.name), kind="team",
            )
            if team.leader_id != request.user.id:
                HackathonNotification.objects.create(
                    recipient=team.leader, hackathon=hackathon, title="A teammate joined",
                    message="{} joined {}.".format(details["full_name"], team.name), kind="team",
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
        expected = request.data.get("expected_amount_paise")
        try:
            expected = None if expected in (None, "") else int(expected)
        except (TypeError, ValueError):
            raise ValidationError({"expected_amount_paise": "Send the amount shown, in paise."})
        payment, created = create_or_reuse_order(pk, request.user, expected)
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
                | Q(bootcamp__created_by=request.user)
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
        bootcamp_filter = request.query_params.get("bootcamp")
        if bootcamp_filter:
            certificates = certificates.filter(bootcamp_id=bootcamp_filter) if bootcamp_filter.isdigit() else certificates.none()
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
        # "Customize certificate" signatures (Community Lead/Member, HOD, Faculty
        # Coordinator, Principal). When sent they replace the two fixed signatures.
        signatories = parse_signatories(request.data.get("signatories"))
        if signatories is not None:
            lead_signature = member_signature = None

        base = {key: value for key, value in request.data.items() if key != "recipients"}
        allowed = {
            field.name for field in Certificate._meta.fields
            if field.name not in (
                "id", "certificate_id", "status", "created_by", "created_at",
                "updated_at", "published_at", "revoked_at", "revoked_reason", "recipient",
                "renderer", "template_ref", "template_version", "template_snapshot", "template",
            )
        }
        base = {key: value for key, value in base.items() if key in allowed}
        for date_field in ("event_date", "completion_date", "issue_date"):
            if base.get(date_field):
                parsed_date = parse_date(str(base[date_field]))
                if not parsed_date:
                    raise ValidationError({date_field: "Enter a valid date in YYYY-MM-DD format."})
                base[date_field] = parsed_date
        for inherited_key in ("hackathon", "bootcamp", "course", "team", "team_name", "award_position", "college"):
            base.pop(inherited_key, None)
        if signatories is not None:
            base.pop("community_lead_signature", None)
            base.pop("community_member_signature", None)
            base.update(legacy_fields(signatories))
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

        bootcamp = None
        eligible_users = {}
        bootcamp_id = request.data.get("bootcamp_id")
        if bootcamp_id and hackathon is None:
            from .attendance_views import certificate_eligibility, is_attendance_admin

            bootcamp = get_object_or_404(Bootcamp, pk=bootcamp_id)
            if bootcamp.created_by_id != request.user.id and not is_attendance_admin(request.user):
                raise ValidationError("You are not authorized to manage certificates for this event.")
            if not bootcamp.certificate_available:
                raise ValidationError({"detail": "Certificates are not enabled for this bootcamp."})
            # Bootcamp certificates go only to students with enough verified attendance.
            eligible_users = {row["user_id"]: row for row in certificate_eligibility(bootcamp)["eligible"]}
            base["bootcamp"] = bootcamp
            base["event_name"] = bootcamp.title
            base["event_date"] = timezone.localtime(bootcamp.starts_at).date()
            base["completion_date"] = timezone.localtime(bootcamp.ends_at).date()
            base["event_mode"] = bootcamp.venue_or_mode or "Offline"

        base["signatory_name"] = str(base.get("signatory_name") or "").strip() or "Community Lead"
        base["signatory_designation"] = str(base.get("signatory_designation") or "").strip() or "Community Lead"
        base["second_signatory_name"] = str(base.get("second_signatory_name") or "").strip() or "Community Member"
        base["second_signatory_designation"] = (
            str(base.get("second_signatory_designation") or "").strip() or "Community Member"
        )

        category = "hackathon" if hackathon is not None else "bootcamp" if bootcamp is not None else None
        base.update(design_choice(request.data, category))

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
                if bootcamp is not None:
                    try:
                        bootcamp_row = eligible_users.get(int(recipient.get("user_id") or 0))
                    except (TypeError, ValueError):
                        bootcamp_row = None
                    if bootcamp_row is None:
                        raise ValidationError({"recipients": "{} is not eligible for this bootcamp's certificate.".format(name)})
                    if not recipient.get("id") and not recipient.get("recipient_id"):
                        recipient_id = bootcamp_row["college_id"] or ""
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
                if recipient_user and bootcamp is not None:
                    existing = Certificate.objects.filter(recipient=recipient_user, bootcamp=bootcamp).exclude(
                        status=Certificate.Status.REVOKED
                    )
                    if existing.exists():
                        if not replace:
                            continue  # a student keeps one bootcamp certificate; skip duplicates
                        for old_certificate in existing:
                            old_certificate.status = Certificate.Status.REVOKED
                            old_certificate.revoked_at = timezone.now()
                            old_certificate.revoked_reason = "Replaced by a newly generated certificate."
                            old_certificate.save(update_fields=["status", "revoked_at", "revoked_reason", "updated_at"])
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
                if signatories:
                    attach_signatories(certificate, signatories)
                CertificateAudit.objects.create(
                    certificate=certificate,
                    actor=request.user,
                    action="created",
                    details={"recipient_name": name, "template": certificate.template, "template_id": certificate.template_ref_id},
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
                frozen = freeze_design(certificate)
                certificate.save(update_fields=["status", "published_at", "updated_at"] + frozen)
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


def course_certificate_manager(user, certificate):
    from .course_views import can_manage_course_certificate

    return can_manage_course_certificate(user, certificate)


def can_view_certificate_record(user, certificate):
    """Which staff may read a certificate record, using each event's existing management rules.

    Courses: the course's creator, instructor or a superuser. Hackathons: the hackathon's
    creator (who issues its certificates) or a superuser. Bootcamps: the bootcamp's creator,
    an attendance administrator (is_attendance_admin) or the Lead who issued it. Certificates
    with no event: the Lead who issued it or a superuser. Students are handled separately and
    see only their own published certificates.
    """
    if certificate.course_id:
        return course_certificate_manager(user, certificate)
    if user.is_superuser:
        return True
    if certificate.hackathon_id:
        return certificate.hackathon.created_by_id == user.id
    if certificate.bootcamp_id:
        from .attendance_views import is_attendance_admin

        return (certificate.bootcamp.created_by_id == user.id or is_attendance_admin(user)
                or certificate.created_by_id == user.id)
    return certificate.created_by_id == user.id


def is_certificate_staff(user):
    return user.role == User.Role.LEAD or user.is_superuser


class CertificateDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self, request, pk):
        if is_certificate_staff(request.user):
            certificate = get_object_or_404(Certificate.objects.select_related("hackathon", "bootcamp", "course"), pk=pk)
            if not can_view_certificate_record(request.user, certificate):
                raise Http404  # another event's certificate: do not reveal that it exists
            return certificate
        return get_object_or_404(Certificate, pk=pk, recipient=request.user, status=Certificate.Status.PUBLISHED)

    def get(self, request, pk):
        return Response(CertificateSerializer(self.get_object(request, pk)).data)

    def patch(self, request, pk):
        if request.user.role != User.Role.LEAD:
            raise ValidationError("Lead access is required to manage certificates.")
        certificate = get_object_or_404(Certificate, pk=pk)
        if certificate.course_id:
            # Course certificates follow the course's rules (creator, instructor or superuser).
            if not course_certificate_manager(request.user, certificate):
                raise Http404
        elif certificate.hackathon and certificate.hackathon.created_by_id != request.user.id:
            raise ValidationError("You are not authorized to manage certificates for this event.")
        elif not certificate.hackathon and certificate.created_by_id != request.user.id:
            raise ValidationError("You are not authorized to manage this certificate.")
        requested_status = request.data.get("status")

        if requested_status == Certificate.Status.PUBLISHED:
            if certificate.status == Certificate.Status.REVOKED:
                raise ValidationError({"status": "Revoked certificates cannot be republished."})
            certificate.status = Certificate.Status.PUBLISHED
            certificate.published_at = timezone.now()
            frozen = freeze_design(certificate)
            certificate.save(update_fields=["status", "published_at", "updated_at"] + frozen)
            CertificateAudit.objects.create(
                certificate=certificate,
                actor=request.user,
                action="published",
                details={"published_at": certificate.published_at.isoformat(), "template_version": certificate.template_version},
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
            reopen_course_completion(certificate)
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


def draw_signatory_row(page, certificate, rows, width, issue_date, kit):
    """The footer for certificates customised with 1-5 signatures (see CertificateSignatory)."""
    navy, gold, muted = kit["navy"], kit["gold"], kit["muted"]
    ImageReader, simpleSplit, stringWidth = kit["ImageReader"], kit["simpleSplit"], kit["stringWidth"]
    # The modern-navy template has a 112pt navy band down the left edge.
    left, right = (136 if kit.get("template") == "modern-navy" else 70), width - 70
    slot = (right - left) / len(rows)
    line_half = min(92, slot / 2 - 12)
    for index, row in enumerate(rows):
        center = left + slot * (index + .5)
        page.setStrokeColor(gold)
        page.setLineWidth(1)
        page.line(center - line_half, 88, center + line_half, 88)
        if row.signature:
            try:
                row.signature.open("rb")
                image_width = min(160, slot - 20)
                page.drawImage(
                    ImageReader(row.signature), center - image_width / 2, 92,
                    width=image_width, height=28, preserveAspectRatio=True, anchor="c", mask="auto",
                )
            except (FileNotFoundError, OSError, ValueError):
                pass
            finally:
                try:
                    row.signature.close()
                except (OSError, ValueError):
                    pass
        page.setFillColor(navy)
        name = row.name or row.get_role_display()
        name_size = 7.5
        while stringWidth(name, "Times-Italic", name_size) > slot - 10 and name_size > 5:
            name_size -= .25
        page.setFont("Times-Italic", name_size)
        page.drawCentredString(center, 77, name)
        page.setFillColor(muted)
        page.setFont("Helvetica", 6.5)
        for line_index, line in enumerate(simpleSplit(row.designation, "Helvetica", 6.5, slot - 10)[:2]):
            page.drawCentredString(center, 67 - line_index * 8, line)

    details = []
    if certificate.team_id:
        details.append("Team ID: {}".format(certificate.team_id))
    details.append("Certificate ID: {}".format(certificate.certificate_id))
    details.append("Issue date: {}".format(issue_date.strftime("%d %B %Y").lstrip("0")))
    page.setFillColor(navy)
    page.setFont("Helvetica-Bold", 7)
    page.drawCentredString(width / 2, 41, "  ·  ".join(details))


def build_general_certificate_pdf(certificate):
    # Certificates made with the template engine print through it; every older record
    # (renderer "legacy", and the SimpleNamespace used for HackathonCertificate) keeps the layout below.
    if getattr(certificate, "renderer", "legacy") == "v2":
        from .certificate_render import certificate_pdf

        return certificate_pdf(certificate)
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
            dates_label = "Course dates" if getattr(certificate, "event_category", "") == "Course" else "Event dates"
            page.drawCentredString(width / 2, y - 3, "{}: {}".format(dates_label, event_dates))

        signature_rows = pdf_signatories(certificate)
        if signature_rows:
            draw_signatory_row(page, certificate, signature_rows, width, issue_date, {
                "navy": navy, "gold": gold, "muted": HexColor("#68758A"),
                "ImageReader": ImageReader, "simpleSplit": simpleSplit, "stringWidth": stringWidth,
                "template": template,
            })
        else:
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
            page.drawCentredString(width / 2, detail_y, "Certificate ID: {}".format(certificate.certificate_id))
            detail_y -= 11
            page.setFillColor(HexColor("#68758A"))
            page.setFont("Helvetica", 7)
            page.drawCentredString(width / 2, detail_y, "Issue date: {}".format(
                issue_date.strftime("%d %B %Y").lstrip("0")
            ))

        # Verification QR, in the empty space to the right above the signatures. Added to the
        # legacy layout without moving anything else on the page.
        from .certificate_render import draw_qr, verify_url

        qr_size = 66
        qr_left, qr_bottom = width - 152, 134
        if draw_qr(page, verify_url(certificate.certificate_id), qr_left, qr_bottom, qr_size):
            page.setFillColor(HexColor("#68758A"))
            page.setFont("Helvetica", 6.5)
            page.drawCentredString(qr_left + qr_size / 2, qr_bottom - 9, "Scan to verify")

        page.showPage()
        page.save()
        return buffer.getvalue()
    except ImportError as pdf_error:
        raise RuntimeError("ReportLab is required to generate certificate PDFs.") from pdf_error


class CertificateDownloadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        if is_certificate_staff(request.user):
            certificate = get_object_or_404(Certificate.objects.select_related("hackathon", "bootcamp", "course", "team"), pk=pk)
            if not can_view_certificate_record(request.user, certificate):
                raise Http404
        else:
            certificate = get_object_or_404(
                Certificate.objects.select_related("hackathon", "team"),
                pk=pk,
                recipient=request.user,
                status=Certificate.Status.PUBLISHED,
            )
        return certificate_file_response(certificate, request)


def certificate_file_response(certificate, request):
    """The PDF download, or with ?as=png a picture of that same PDF for on-screen previews."""
    pdf = build_general_certificate_pdf(certificate)
    if request.query_params.get("as") == "png":
        from .certificate_render import pdf_to_png

        response = HttpResponse(pdf_to_png(pdf, 1100), content_type="image/png")
        response["Cache-Control"] = "private, no-store"
        return response
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="{}.pdf"'.format(certificate.certificate_id)
    return response


CERTIFICATE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{3,39}$")


class CertificateVerificationView(APIView):
    """Public: confirms a certificate against the stored record (never from the ID's shape alone)."""

    authentication_classes = []
    permission_classes = []

    def get(self, request, certificate_id):
        from .certificate_render import institution, verify_url

        certificate_id = str(certificate_id or "").strip()
        inst = institution()
        issuer = {
            "organization": "Student-Led Tech Community (SLTC)",
            "college": inst["college"],
            "place": inst["place"],
            "department": inst["department"],
        }
        if not CERTIFICATE_ID_PATTERN.match(certificate_id):
            return Response(dict(issuer, certificate_id=certificate_id[:60], verified=False, status="malformed"))
        certificate = Certificate.objects.filter(certificate_id=certificate_id).first()
        if certificate and certificate.status == Certificate.Status.REVOKED:
            # The course screen tells Leads the revocation reason is shown on this record.
            return Response(dict(
                issuer,
                certificate_id=certificate.certificate_id,
                verified=False,
                status="revoked",
                revoked_reason=getattr(certificate, "revoked_reason", "") or "",
                revoked_at=certificate.revoked_at,
            ))
        if not certificate or certificate.status != Certificate.Status.PUBLISHED:
            return Response(dict(issuer, certificate_id=certificate_id, verified=False, status="invalid"))
        if certificate.course_id or certificate.event_category == "Course":
            event_type = "Course"
        elif certificate.bootcamp_id:
            event_type = "Bootcamp"
        elif certificate.hackathon_id:
            event_type = "Hackathon"
        else:
            event_type = certificate.event_category or "Event"
        # Public: only what a printed certificate already shows. No internal IDs or contact details.
        return Response(dict(
            issuer,
            certificate_id=certificate.certificate_id,
            recipient_name=certificate.recipient_name,
            certificate_title=certificate.title,
            certificate_category=certificate.certificate_type,
            event_name=certificate.event_name,
            event_type=event_type,
            award_position=certificate.award_position,
            issue_date=certificate.issue_date or timezone.localtime(certificate.published_at or certificate.created_at).date(),
            verify_url=verify_url(certificate.certificate_id),
            verified=True,
            status="published",
        ))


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
        # Grouped in Python rather than with TruncMonth: on MySQL, month truncation in a named
        # time zone needs the server's time zone tables. localtime() uses the active time zone
        # (settings.TIME_ZONE, Asia/Kolkata), exactly as TruncMonth did.
        registrations_by_month = sorted(Counter(
            timezone.localtime(registered_at).date().replace(day=1)
            for registered_at in HackathonRegistration.objects.filter(
                registered_at__gte=now - timedelta(days=180)
            ).values_list("registered_at", flat=True)
            if registered_at is not None
        ).items())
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
                    {"month": month.strftime("%b %Y"), "total": total}
                    for month, total in registrations_by_month
                ],
                "hackathon_participation_by_domain": [
                    {"domain": item["theme"] or "Uncategorized", "registrations": item["registrations"]}
                    for item in domain_rows
                ],
                "hackathon_submission_statuses": list(submission_statuses),
            }
        )
