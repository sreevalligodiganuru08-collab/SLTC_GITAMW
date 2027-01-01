import base64
import hmac
import re

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers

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
    HackathonFeedbackForm,
    HackathonFeedbackQuestion,
    HackathonRegistration,
    HackathonSubmission,
    HackathonNotification,
    HackathonCertificate,
    ProblemStatement,
    Team,
    TeamMembership,
    TeamInvitation,
    MentoringRegistration,
    MentoringSession,
    User,
)


class PublicUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "email", "full_name", "role", "position"]


class RegistrationSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=160)
    username = serializers.RegexField(r"^[A-Za-z0-9_.-]{3,30}$")
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False)
    role = serializers.ChoiceField(choices=User.Role.choices)
    lead_invite_code = serializers.CharField(
        write_only=True, required=False, allow_blank=True, trim_whitespace=False
    )

    def validate_username(self, value):
        value = value.strip().lower()
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("That username is already in use.")
        return value

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("That email address is already registered.")
        return value

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})

        candidate = User(
            username=attrs["username"],
            email=attrs["email"],
            full_name=attrs["full_name"],
        )
        validate_password(attrs["password"], candidate)

        if attrs["role"] == User.Role.LEAD:
            expected_code = settings.SLTC_LEAD_INVITE_CODE
            submitted_code = attrs.get("lead_invite_code", "")
            if not expected_code or not hmac.compare_digest(
                submitted_code.encode("utf-8"), expected_code.encode("utf-8")
            ):
                raise serializers.ValidationError(
                    {"lead_invite_code": "A valid lead invitation code is required."}
                )
        return attrs

    def create(self, validated_data):
        validated_data.pop("password_confirm")
        validated_data.pop("lead_invite_code", None)
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        try:
            with transaction.atomic():
                user.save()
        except IntegrityError:
            if User.objects.filter(username__iexact=user.username).exists():
                raise serializers.ValidationError(
                    {"username": "That username is already in use."}
                )
            if User.objects.filter(email__iexact=user.email).exists():
                raise serializers.ValidationError(
                    {"email": "That email address is already registered."}
                )
            raise
        return user


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    role = serializers.ChoiceField(choices=User.Role.choices)


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "email", "full_name", "role", "position"]
        read_only_fields = ["id", "role"]

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        if getattr(getattr(request, "user", None), "role", None) != User.Role.LEAD:
            fields["position"].read_only = True
        return fields

    def validate_username(self, value):
        value = value.strip().lower()
        if User.objects.filter(~Q(pk=self.instance.pk), username__iexact=value).exists():
            raise serializers.ValidationError("That username is already in use.")
        return value

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(~Q(pk=self.instance.pk), email__iexact=value).exists():
            raise serializers.ValidationError("That email address is already registered.")
        return value


class ManagedFieldsMixin:
    def get_fields(self):
        fields = super().get_fields()
        if "created_by" in fields:
            fields["created_by"].read_only = True
        for field in ("created_at", "updated_at"):
            if field in fields:
                fields[field].read_only = True
        return fields


class EventScheduleMixin:
    event_label = "event"

    def validate(self, attrs):
        starts_at = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        ends_at = attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        deadline = attrs.get(
            "registration_deadline",
            getattr(self.instance, "registration_deadline", None),
        )
        if starts_at and ends_at and ends_at <= starts_at:
            raise serializers.ValidationError(
                {"ends_at": "The end time must be after the start time."}
            )
        if starts_at and deadline and deadline > starts_at:
            raise serializers.ValidationError(
                {"registration_deadline": f"Registration must close before the {self.event_label} starts."}
            )
        return attrs


class CourseSerializer(ManagedFieldsMixin, serializers.ModelSerializer):
    resources = serializers.ListField(
        child=serializers.URLField(), required=False, default=list
    )

    class Meta:
        model = Course
        fields = ["id", "title", "description", "resources", "is_published", "created_by", "created_at", "updated_at"]


class EnrollmentSerializer(serializers.ModelSerializer):
    course = CourseSerializer(read_only=True)
    user = PublicUserSerializer(read_only=True)

    class Meta:
        model = Enrollment
        fields = ["id", "user", "course", "status", "created_at"]


class EnrollmentUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Enrollment
        fields = ["id", "course", "status", "created_at"]
        read_only_fields = ["id", "course", "created_at"]


class BootcampSerializer(EventScheduleMixin, ManagedFieldsMixin, serializers.ModelSerializer):
    event_label = "bootcamp"
    topics = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    agenda = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    eligible_departments = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    eligible_years = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    # The poster file itself is private; it is shown through /api/bootcamps/<id>/banner/.
    banner = serializers.FileField(write_only=True, required=False, allow_null=True)
    banner_download = serializers.SerializerMethodField()
    approved_count = serializers.SerializerMethodField()

    class Meta:
        model = Bootcamp
        fields = [
            "id", "title", "short_description", "description", "starts_at", "ends_at",
            "registration_opens_at", "registration_deadline", "banner", "banner_download", "topics", "agenda",
            "instructor", "venue_or_mode", "eligibility", "eligible_departments",
            "eligible_years", "max_participants", "certificate_available", "min_sessions_for_certificate",
            "is_published", "approved_count", "created_by", "created_at", "updated_at",
        ]
        read_only_fields = ["min_sessions_for_certificate"]

    def validate_banner(self, value):
        if value and value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Poster images must be 5 MB or smaller.")
        if value and value.name.rsplit(".", 1)[-1].lower() not in {"png", "jpg", "jpeg", "webp"}:
            raise serializers.ValidationError("Upload the poster as a PNG, JPG or WebP image.")
        return value

    def get_banner_download(self, instance):
        if not instance.banner:
            return None
        # The update time busts the browser cache when the poster is replaced.
        return "/api/bootcamps/{}/banner/?v={}".format(instance.pk, int(instance.updated_at.timestamp()) if instance.updated_at else 0)

    def get_approved_count(self, instance):
        return instance.registrations.filter(status=BootcampRegistration.Status.APPROVED).count()


class BootcampRegistrationSerializer(serializers.ModelSerializer):
    bootcamp = BootcampSerializer(read_only=True)
    user = PublicUserSerializer(read_only=True)

    class Meta:
        model = BootcampRegistration
        fields = [
            "id", "user", "bootcamp", "student_name", "college_id", "department",
            "year_of_study", "phone_number", "status", "attendance_status",
            "participation_status", "remarks", "certificate_eligible", "created_at",
        ]
        read_only_fields = ["id", "user", "bootcamp", "created_at"]


class BootcampFeedbackSerializer(serializers.ModelSerializer):
    bootcamp = BootcampSerializer(read_only=True)
    user = PublicUserSerializer(read_only=True)

    class Meta:
        model = BootcampFeedback
        fields = [
            "id", "user", "bootcamp", "overall_rating", "content_rating",
            "instructor_rating", "organization_rating", "comments", "suggestions",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "user", "bootcamp", "created_at", "updated_at"]


class HackathonRoundSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    description = serializers.CharField(required=False, allow_blank=True)
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    submission_deadline = serializers.DateTimeField(required=False, allow_null=True)
    submission_instructions = serializers.CharField(required=False, allow_blank=True)
    allowed_file_types = serializers.ListField(
        child=serializers.RegexField(r"^\.[a-zA-Z0-9]{1,10}$"), required=False, default=list
    )
    max_upload_mb = serializers.IntegerField(required=False, min_value=1, max_value=10, default=10)
    editable_until_deadline = serializers.BooleanField(required=False, default=True)
    evaluation_criteria = serializers.ListField(
        child=serializers.DictField(), required=False, default=list
    )
    submission_fields = serializers.ListField(child=serializers.DictField(), required=False, default=list)

    def validate_submission_fields(self, value):
        normalized = []
        keys = set()
        for index, item in enumerate(value):
            key = str(item.get("key", "")).strip()
            label = str(item.get("label", "")).strip()
            kind = str(item.get("type", "text")).lower()
            if not key or len(key) > 64 or not re.match(r"^[a-zA-Z][a-zA-Z0-9_-]*$", key):
                raise serializers.ValidationError("Each submission field needs a valid key.")
            if key.lower() in keys:
                raise serializers.ValidationError("Submission field keys must be unique within a round.")
            if not label or len(label) > 100 or kind not in {"text", "url", "file"}:
                raise serializers.ValidationError("Each field needs a label and a supported type (text, url, file).")
            keys.add(key.lower())
            field = {"key": key, "label": label, "type": kind, "required": bool(item.get("required", False))}
            if item.get("instructions"):
                field["instructions"] = str(item["instructions"])[:500]
            if kind == "file":
                extensions = item.get("allowed_file_types", [])
                if not isinstance(extensions, list) or any(not re.match(r"^\.[a-zA-Z0-9]{1,10}$", str(ext)) for ext in extensions):
                    raise serializers.ValidationError("File fields need valid allowed_file_types extensions.")
                safe_extensions = {
                    ".pdf", ".zip", ".7z", ".tar", ".gz", ".png", ".jpg", ".jpeg", ".webp",
                    ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".txt", ".md", ".ipynb",
                    ".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".csv", ".mp4", ".mov",
                }
                if any(str(ext).lower() not in safe_extensions for ext in extensions):
                    raise serializers.ValidationError("One or more file extensions are not supported for uploads.")
                try:
                    max_files = int(item.get("max_files", 1))
                    max_upload_mb = int(item.get("max_upload_mb", 10))
                except (TypeError, ValueError):
                    raise serializers.ValidationError("File field limits must be whole numbers.")
                field["allowed_file_types"] = [str(ext).lower() for ext in extensions]
                field["max_files"] = min(10, max(1, max_files))
                field["max_upload_mb"] = min(10, max(1, max_upload_mb))
            if kind == "text":
                try:
                    max_length = int(item.get("max_length", 2000))
                except (TypeError, ValueError):
                    raise serializers.ValidationError("Text field max_length must be a whole number.")
                field["max_length"] = min(10000, max(1, max_length))
            normalized.append(field)
        return normalized

    def validate_evaluation_criteria(self, value):
        names = set()
        total = 0
        for criterion in value:
            name = str(criterion.get("name", "")).strip()
            try:
                maximum = int(criterion.get("max_score"))
            except (TypeError, ValueError):
                raise serializers.ValidationError("Each criterion needs an integer max_score.")
            if not name or len(name) > 100 or maximum < 1 or maximum > 100:
                raise serializers.ValidationError("Criteria need a name and a max_score between 1 and 100.")
            if name.lower() in names:
                raise serializers.ValidationError("Evaluation criterion names must be unique within a round.")
            names.add(name.lower())
            total += maximum
        if total > 500:
            raise serializers.ValidationError("The configured evaluation total cannot exceed 500 points.")
        return [{**criterion, "name": str(criterion["name"]).strip(), "max_score": int(criterion["max_score"])} for criterion in value]

    def validate(self, attrs):
        if attrs["ends_at"] <= attrs["starts_at"]:
            raise serializers.ValidationError(
                {"ends_at": "The round end time must be after its start time."}
            )
        deadline = attrs.get("submission_deadline")
        if deadline and deadline < attrs["starts_at"]:
            raise serializers.ValidationError(
                {"submission_deadline": "The submission deadline cannot be before the round starts."}
            )
        if deadline and deadline > attrs["ends_at"]:
            raise serializers.ValidationError(
                {"submission_deadline": "The submission deadline cannot be after the round ends."}
            )
        return attrs


class HackathonSerializer(EventScheduleMixin, ManagedFieldsMixin, serializers.ModelSerializer):
    event_label = "hackathon"
    domain_selection_mode = serializers.ChoiceField(
        choices=["single", "multiple"], required=False, default="single"
    )
    domains = serializers.ListField(
        child=serializers.CharField(max_length=120, trim_whitespace=True),
        required=False, write_only=True,
    )
    problem_statements = serializers.ListField(
        child=serializers.CharField(), required=False, default=list
    )
    rounds = serializers.ListField(
        child=HackathonRoundSerializer(), required=False, default=list
    )
    banner = serializers.FileField(write_only=True, required=False, allow_null=True)
    banner_download = serializers.SerializerMethodField()

    class Meta:
        model = Hackathon
        fields = [
            "id", "title", "description", "short_description", "starts_at", "ends_at",
            "registration_opens_at", "registration_deadline", "problem_statement_reveal_at", "theme", "domain_selection_mode", "domains", "venue_or_mode", "banner", "banner_download",
            "eligibility", "participant_requirements", "prize_details", "rules", "min_team_size", "max_team_size",
            "allow_solo", "allow_teams", "registration_limit", "allow_team_changes_after_deadline",
            "registration_fee_enabled", "registration_fee_per_person", "solo_registration_fee",
            "problem_statements", "rounds",
            "is_published", "results_published", "created_by",
            "created_at", "updated_at",
        ]

    def validate_banner(self, value):
        if value and value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Banner images must be 5 MB or smaller.")
        if value and value.name.rsplit(".", 1)[-1].lower() not in {"png", "jpg", "jpeg", "webp"}:
            raise serializers.ValidationError("Use a PNG, JPG, or WebP banner image.")
        return value

    def get_banner_download(self, instance):
        if not instance.banner:
            return None
        return "/api/hackathons/{}/banner/".format(instance.pk)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        minimum = attrs.get("min_team_size", getattr(self.instance, "min_team_size", 1))
        maximum = attrs.get("max_team_size", getattr(self.instance, "max_team_size", 5))
        allow_solo = attrs.get("allow_solo", getattr(self.instance, "allow_solo", True))
        allow_teams = attrs.get("allow_teams", getattr(self.instance, "allow_teams", True))
        rounds = attrs.get("rounds", [])
        domains = attrs.get("domains")
        domain_mode = attrs.get(
            "domain_selection_mode",
            getattr(self.instance, "domain_selection_mode", "single"),
        )
        fee_enabled = attrs.get(
            "registration_fee_enabled",
            getattr(self.instance, "registration_fee_enabled", False),
        )
        fee = attrs.get(
            "registration_fee_per_person",
            getattr(self.instance, "registration_fee_per_person", 0),
        )
        if fee_enabled and fee <= 0:
            raise serializers.ValidationError({"registration_fee_per_person": "Enter a fee greater than zero when registration fees are enabled."})
        if fee < 0:
            raise serializers.ValidationError({"registration_fee_per_person": "Registration fee cannot be negative."})
        solo_fee = attrs.get("solo_registration_fee", getattr(self.instance, "solo_registration_fee", None))
        if solo_fee is not None and solo_fee < 0:
            raise serializers.ValidationError({"solo_registration_fee": "The solo fee cannot be negative."})
        if fee_enabled and solo_fee is not None and solo_fee <= 0:
            raise serializers.ValidationError({"solo_registration_fee": "Enter a solo fee greater than zero, or leave it empty to use the per-person fee."})
        event_start = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        event_end = attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        if minimum > maximum:
            raise serializers.ValidationError({"max_team_size": "Maximum team size must be at least the minimum."})
        if not allow_solo and minimum < 2:
            raise serializers.ValidationError({"min_team_size": "Set a team minimum of 2 when solo entries are disabled."})
        if not allow_solo and not allow_teams:
            raise serializers.ValidationError({"allow_teams": "Enable solo participation or team participation."})
        if domains is None:
            domain_names = list(self.instance.domains.filter(is_available=True).values_list("name", flat=True)) if self.instance else []
        else:
            domain_names = [name.strip() for name in domains]
            normalized = [name.casefold() for name in domain_names]
            if any(not name for name in domain_names):
                raise serializers.ValidationError({"domains": "Domain names cannot be empty."})
            if len(normalized) != len(set(normalized)):
                raise serializers.ValidationError({"domains": "Domain names must be unique."})
        is_published = attrs.get("is_published", getattr(self.instance, "is_published", False))
        if is_published or domains is not None or not self.instance:
            if domain_mode == "single" and len(domain_names) != 1:
                raise serializers.ValidationError({"domains": "Single Fixed Domain requires exactly one domain."})
            if domain_mode == "multiple" and len(domain_names) < 2:
                raise serializers.ValidationError({"domains": "Add at least two domains when students choose one."})
        previous_end = None
        for index, round_item in enumerate(rounds):
            start, end = round_item["starts_at"], round_item["ends_at"]
            if event_start and start < event_start or event_end and end > event_end:
                raise serializers.ValidationError({"rounds": "Round {} must fall within the hackathon dates.".format(index + 1)})
            if previous_end and start < previous_end:
                raise serializers.ValidationError({"rounds": "Round {} must start after the previous round ends.".format(index + 1)})
            previous_end = end
        opens = attrs.get("registration_opens_at", getattr(self.instance, "registration_opens_at", None))
        closes = attrs.get("registration_deadline", getattr(self.instance, "registration_deadline", None))
        if opens and closes and closes <= opens:
            raise serializers.ValidationError({"registration_deadline": "Registration must close after it opens."})
        if opens and event_start and opens >= event_start:
            raise serializers.ValidationError({"registration_opens_at": "Registration must open before the hackathon starts."})
        reveal_at = attrs.get("problem_statement_reveal_at", getattr(self.instance, "problem_statement_reveal_at", None))
        if attrs.get("is_published", getattr(self.instance, "is_published", False)) and not reveal_at:
            raise serializers.ValidationError({"problem_statement_reveal_at": "Set the problem statement reveal date and time before publishing."})
        if reveal_at and event_start and reveal_at < event_start:
            raise serializers.ValidationError({"problem_statement_reveal_at": "Problem statements cannot be revealed before the hackathon starts."})
        if reveal_at and event_end and reveal_at > event_end:
            raise serializers.ValidationError({"problem_statement_reveal_at": "Problem statements must be revealed before the hackathon ends."})
        results_published = attrs.get("results_published", getattr(self.instance, "results_published", False))
        if self.instance and results_published and not self.instance.results_published:
            submissions = HackathonSubmission.objects.filter(registration__hackathon=self.instance)
            if not submissions.exists():
                raise serializers.ValidationError({"results_published": "Submit and evaluate at least one round before publishing results."})
            if submissions.filter(evaluation_score__isnull=True).exists():
                raise serializers.ValidationError({"results_published": "Assign a score to every submitted team across all rounds before publishing results."})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["domains"] = [
            {"id": domain.id, "name": domain.name,
             "registration_count": domain.registrations.count()}
            for domain in instance.domains.filter(is_available=True)
        ]
        request = self.context.get("request")
        if (
            request and getattr(request.user, "role", None) != User.Role.LEAD
            and instance.problem_statement_reveal_at
            and instance.problem_statement_reveal_at > timezone.now()
        ):
            # Keep legacy JSON problem text private too; students must not be able
            # to bypass the published problem statement endpoint before reveal.
            data["problem_statements"] = []
        return data

    def create(self, validated_data):
        domains = validated_data.pop("domains", [])
        hackathon = super().create(validated_data)
        self._sync_domains(hackathon, domains)
        return hackathon

    def update(self, instance, validated_data):
        domains = validated_data.pop("domains", None)
        # An edit without a new image keeps the current banner; an empty value never erases it.
        if "banner" in validated_data and not validated_data["banner"]:
            validated_data.pop("banner")
        with transaction.atomic():
            locked_instance = Hackathon.objects.select_for_update().get(pk=instance.pk)
            was_fee_enabled = locked_instance.registration_fee_enabled
            hackathon = super().update(locked_instance, validated_data)
            if was_fee_enabled and not hackathon.registration_fee_enabled:
                # Teams with no created order have no payable snapshot; disabling
                # the fee confirms those registrations as free. Existing payment
                # records retain their immutable fee/order snapshot.
                HackathonRegistration.objects.filter(
                    hackathon=hackathon,
                    payment_status=HackathonRegistration.PaymentStatus.AWAITING_PAYMENT,
                ).filter(team__payment__isnull=True).update(
                    payment_status=HackathonRegistration.PaymentStatus.CONFIRMED
                )
            if domains is not None:
                self._sync_domains(hackathon, domains)
        return hackathon

    @staticmethod
    def _sync_domains(hackathon, names):
        desired = {name.strip().casefold(): name.strip() for name in names}
        existing = {domain.normalized_name: domain for domain in hackathon.domains.all()}
        for normalized, domain in existing.items():
            if normalized not in desired:
                if domain.registrations.exists():
                    domain.is_available = False
                    domain.save(update_fields=["is_available"])
                else:
                    domain.delete()
        for normalized, name in desired.items():
            if normalized in existing:
                domain = existing[normalized]
                if not domain.is_available:
                    domain.is_available = True
                    domain.save(update_fields=["is_available"])
            else:
                HackathonDomain.objects.create(hackathon=hackathon, name=name)


class ProblemStatementSerializer(serializers.ModelSerializer):
    created_by = PublicUserSerializer(read_only=True)
    domain = serializers.SerializerMethodField()
    domain_id = serializers.PrimaryKeyRelatedField(
        source="domain", queryset=HackathonDomain.objects.all(),
        write_only=True, required=False, allow_null=True,
    )
    reference_file = serializers.FileField(write_only=True, required=False, allow_null=True)
    reference_download = serializers.SerializerMethodField()

    def get_reference_download(self, instance):
        if not instance.reference_file:
            return None
        return {
            "name": instance.reference_file.name.rsplit("/", 1)[-1],
            "download_url": "/api/problem-statements/{}/reference/".format(instance.pk),
        }

    def get_domain(self, instance):
        if not instance.domain_id:
            return None
        return {"id": instance.domain_id, "name": instance.domain.name}

    def validate(self, attrs):
        hackathon = attrs.get("hackathon", getattr(self.instance, "hackathon", None))
        domain = attrs.get("domain", getattr(self.instance, "domain", None))
        title = attrs.get("title", getattr(self.instance, "title", "")).strip()
        if title and hackathon:
            duplicates = ProblemStatement.objects.filter(hackathon=hackathon, title__iexact=title)
            if self.instance:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                raise serializers.ValidationError({"title": "A problem statement with this title already exists for this hackathon."})
        if domain and hackathon and domain.hackathon_id != hackathon.pk:
            raise serializers.ValidationError({"domain_id": "Choose a domain belonging to this hackathon."})
        if "domain" in attrs and domain and not domain.is_available:
            raise serializers.ValidationError({"domain_id": "Choose an available hackathon domain."})
        if self.instance and self.instance.selected_by_teams.exists():
            selected = self.instance.selected_by_teams.all()
            if "domain" in attrs and selected.exclude(selected_domain=domain).exists():
                raise serializers.ValidationError({"domain_id": "This statement is already selected by a team in another domain."})
            if attrs.get("is_published") is False:
                raise serializers.ValidationError({"is_published": "A statement selected by a team cannot be unpublished."})
        return attrs

    class Meta:
        model = ProblemStatement
        fields = [
            "id", "hackathon", "title", "category", "difficulty", "description",
            "domain", "domain_id", "constraints", "deliverables", "submission_requirements", "reference_file",
            "reference_download", "is_published", "created_by", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]

    def validate_reference_file(self, value):
        if value and value.size > 10 * 1024 * 1024:
            raise serializers.ValidationError("Reference files must be 10 MB or smaller.")
        return value


class TeamMembershipSerializer(serializers.ModelSerializer):
    user = PublicUserSerializer(read_only=True)
    is_leader = serializers.SerializerMethodField()

    class Meta:
        model = TeamMembership
        fields = ["id", "user", "joined_at", "is_leader"]

    def get_is_leader(self, obj):
        return obj.team.leader_id == obj.user_id


class TeamSerializer(serializers.ModelSerializer):
    leader = PublicUserSerializer(read_only=True)
    memberships = TeamMembershipSerializer(many=True, read_only=True)
    member_count = serializers.IntegerField(source="memberships.count", read_only=True)
    invite_code = serializers.CharField(read_only=True, required=False)
    selected_domains = serializers.SerializerMethodField()
    selected_domain = serializers.SerializerMethodField()
    selected_problem_statement = ProblemStatementSerializer(read_only=True)
    submissions = serializers.SerializerMethodField()
    payment = serializers.SerializerMethodField()
    fee = serializers.SerializerMethodField()
    roster = serializers.SerializerMethodField()
    invitations = serializers.SerializerMethodField()

    def _can_see_roster(self, instance):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return False
        return user.role == User.Role.LEAD or any(member.user_id == user.id for member in instance.memberships.all())

    def get_fee(self, instance):
        from .hackathon_registration import team_fee

        return team_fee(instance)

    def get_roster(self, instance):
        """Confirmed members with their registration details (team members and Leads only)."""
        if not self._can_see_roster(instance):
            return []
        from .hackathon_registration import participant_payload

        registrations = {row.user_id: row for row in instance.registrations.all()}
        rows = []
        for member in instance.memberships.all():
            details = participant_payload(registrations.get(member.user_id), member.user)
            rows.append(dict(details, user_id=member.user_id, email=member.user.email,
                             role="leader" if member.user_id == instance.leader_id else "member",
                             status="confirmed", joined_at=member.joined_at,
                             payment_status=getattr(registrations.get(member.user_id), "payment_status", "")))
        return rows

    def get_invitations(self, instance):
        if not self._can_see_roster(instance):
            return []
        from .hackathon_registration import invitation_payload

        return [invitation_payload(item) for item in instance.invitations.exclude(email="")]

    def get_selected_domain(self, instance):
        if not instance.selected_domain_id:
            return None
        return {"id": instance.selected_domain_id, "name": instance.selected_domain.name}

    def get_selected_domains(self, instance):
        domains = HackathonDomain.objects.filter(
            registrations__team=instance
        ).distinct().order_by("id")
        return [{"id": domain.id, "name": domain.name} for domain in domains]

    def get_submissions(self, instance):
        entries = []
        request = self.context.get("request")
        can_view_evaluation = instance.hackathon.results_published or (
            request and getattr(request.user, "role", None) == User.Role.LEAD
        )
        for registration in instance.registrations.prefetch_related("submissions__files"):
            for submission in registration.submissions.all():
                row = {
                    "id": submission.pk,
                    "round_name": submission.round_name,
                    "status": submission.evaluation_status,
                    "submitted_at": submission.submitted_at,
                    "submission_url": submission.submission_url,
                    "files": [{
                        "name": item.original_name,
                        "download_url": "/api/submission-files/{}/download/".format(item.pk),
                    } for item in submission.files.all()],
                }
                if can_view_evaluation:
                    row["score"] = submission.evaluation_score
                    row["feedback"] = submission.evaluation_notes
                entries.append(row)
        return entries

    def get_payment(self, instance):
        payment = getattr(instance, "payment", None)
        if payment is None:
            from .hackathon_registration import charged_as, per_person_fee

            count = instance.memberships.count()
            return {
                "status": "awaiting_payment" if instance.hackathon.registration_fee_enabled else "confirmed",
                "fee_per_person": "{:.2f}".format(per_person_fee(instance.hackathon, charged_as(instance, instance.hackathon, count))),
                "participant_count": instance.memberships.count(),
                "amount_paise": None,
                "order_ready": False,
            }
        return {
            "status": payment.status,
            "fee_per_person": str(payment.fee_per_person),
            "participant_count": payment.participant_count,
            "amount_paise": payment.amount_paise,
            "order_ready": bool(payment.razorpay_order_id),
            "reference": payment.verified_reference,
            "successful_at": payment.successful_at,
        }

    class Meta:
        model = Team
        fields = ["id", "hackathon", "name", "participation_type", "leader", "memberships", "member_count", "selected_domains", "selected_domain", "selected_problem_statement", "submissions", "payment", "fee", "roster", "invitations", "invite_code", "created_at"]
        read_only_fields = ["id", "leader", "memberships", "member_count", "created_at"]


class HackathonNotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = HackathonNotification
        fields = ["id", "hackathon", "title", "message", "kind", "is_read", "created_at"]
        read_only_fields = ["id", "hackathon", "title", "message", "kind", "created_at"]


class HackathonCertificateSerializer(serializers.ModelSerializer):
    hackathon = serializers.CharField(source="registration.hackathon.title", read_only=True)
    team_name = serializers.CharField(source="registration.team_name", read_only=True)
    team_id = serializers.IntegerField(source="registration.team_id", read_only=True, allow_null=True)
    college = serializers.SerializerMethodField()
    event_start_date = serializers.SerializerMethodField()
    event_end_date = serializers.SerializerMethodField()
    verify_url = serializers.SerializerMethodField()

    class Meta:
        model = HackathonCertificate
        fields = [
            "id", "certificate_id", "category", "hackathon", "team_name", "team_id",
            "college", "event_start_date", "event_end_date", "issued_at", "verify_url",
        ]
        read_only_fields = fields

    def get_verify_url(self, obj):
        from .certificate_render import verify_url

        return verify_url(obj.certificate_id)

    def get_college(self, obj):
        return "Gounthami Institute of Technology and Management for Women ( Autonomous )"

    def get_event_start_date(self, obj):
        return timezone.localtime(obj.registration.hackathon.starts_at).date().isoformat()

    def get_event_end_date(self, obj):
        return timezone.localtime(obj.registration.hackathon.ends_at).date().isoformat()


class CertificateSerializer(serializers.ModelSerializer):
    recipient_user = serializers.SerializerMethodField()
    hackathon_id = serializers.IntegerField(read_only=True)
    bootcamp_id = serializers.IntegerField(read_only=True)
    team_id = serializers.IntegerField(read_only=True)
    event_start_date = serializers.SerializerMethodField()
    event_end_date = serializers.SerializerMethodField()
    community_lead_signature_data = serializers.SerializerMethodField()
    community_member_signature_data = serializers.SerializerMethodField()
    signatories = serializers.SerializerMethodField()
    # The same public verification address the certificate's QR code encodes.
    verify_url = serializers.SerializerMethodField()

    class Meta:
        model = Certificate
        fields = [
            "id", "certificate_id",             "recipient", "recipient_user", "recipient_name",
            "registration_number", "department", "college", "certificate_type", "event_name",
            "event_category", "event_description", "event_date", "completion_date",
            "issue_date", "event_mode", "template", "title", "description",
            "achievement_statement", "signatory_name", "signatory_designation",
            "second_signatory_name", "second_signatory_designation", "status",
            "community_lead_signature_data", "community_member_signature_data", "signatories",
            "hackathon_id", "bootcamp_id", "team_id", "team_name", "award_position",
            "event_start_date", "event_end_date",
            "created_at", "updated_at", "published_at", "revoked_at", "revoked_reason",
            "renderer", "template_ref", "template_version", "verify_url",
        ]
        read_only_fields = [
            "id", "certificate_id", "status", "created_at", "updated_at",
            "published_at", "revoked_at", "renderer", "template_ref", "template_version",
        ]

    def get_verify_url(self, obj):
        from .certificate_render import verify_url

        return verify_url(obj.certificate_id)

    def get_recipient_user(self, obj):
        if not obj.recipient:
            return None
        return {"id": obj.recipient.id, "full_name": obj.recipient.full_name, "username": obj.recipient.username}

    def get_community_lead_signature_data(self, obj):
        return self._signature_data(obj.community_lead_signature)

    def get_community_member_signature_data(self, obj):
        return self._signature_data(obj.community_member_signature)

    def get_signatories(self, obj):
        from .certificate_signatories import signatories_payload

        return signatories_payload(obj)

    @staticmethod
    def _signature_data(signature):
        if not signature:
            return ""
        try:
            signature.open("rb")
            return "data:image/png;base64,{}".format(base64.b64encode(signature.read()).decode("ascii"))
        finally:
            signature.close()

    def get_event_start_date(self, obj):
        if obj.hackathon_id:
            return timezone.localtime(obj.hackathon.starts_at).date().isoformat()
        return (obj.event_date.isoformat() if hasattr(obj.event_date, "isoformat") else str(obj.event_date)) if obj.event_date else None

    def get_event_end_date(self, obj):
        if obj.hackathon_id:
            return timezone.localtime(obj.hackathon.ends_at).date().isoformat()
        return (obj.completion_date.isoformat() if hasattr(obj.completion_date, "isoformat") else str(obj.completion_date)) if obj.completion_date else None


class HackathonRegistrationSummarySerializer(serializers.ModelSerializer):
    user = PublicUserSerializer(read_only=True)
    hackathon = HackathonSerializer(read_only=True)
    team = TeamSerializer(read_only=True)
    selected_domains = serializers.SerializerMethodField()

    def get_selected_domains(self, instance):
        return [{"id": domain.id, "name": domain.name} for domain in instance.selected_domains.all()]

    class Meta:
        model = HackathonRegistration
        fields = ["id", "user", "hackathon", "team_name", "team", "selected_domains", "registered_at"]


class HackathonSubmissionSerializer(serializers.ModelSerializer):
    registration = HackathonRegistrationSummarySerializer(read_only=True)
    files = serializers.SerializerMethodField()
    submission_data = serializers.JSONField(read_only=True)
    score_breakdown = serializers.JSONField(read_only=True)

    def get_files(self, instance):
        return [{
            "id": item.pk,
            "name": item.original_name,
            "uploaded_at": item.uploaded_at,
            "download_url": "/api/submission-files/{}/download/".format(item.pk),
            "field_key": item.field_key,
        } for item in instance.files.all()]

    class Meta:
        model = HackathonSubmission
        fields = [
            "id", "registration", "round_name", "submission_url", "submission_notes",
            "project_description", "evaluation_status", "evaluation_notes", "evaluation_score",
            "score_breakdown", "submission_data", "files", "submitted_at", "updated_at",
        ]


class HackathonStudentSubmissionSerializer(serializers.ModelSerializer):
    files = serializers.SerializerMethodField()
    submission_data = serializers.JSONField(read_only=True)

    def get_files(self, instance):
        return [{
            "id": item.pk,
            "name": item.original_name,
            "uploaded_at": item.uploaded_at,
            "download_url": "/api/submission-files/{}/download/".format(item.pk),
            "field_key": item.field_key,
        } for item in instance.files.all()]

    class Meta:
        model = HackathonSubmission
        fields = [
            "id", "round_name", "submission_url", "submission_notes",
            "project_description", "evaluation_status", "evaluation_notes", "evaluation_score",
            "submission_data", "is_resubmission_enabled", "files", "submitted_at",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not instance.registration.hackathon.results_published:
            data.pop("evaluation_status", None)
            data.pop("evaluation_notes", None)
            data.pop("evaluation_score", None)
        return data


class HackathonRegistrationSerializer(serializers.ModelSerializer):
    user = PublicUserSerializer(read_only=True)
    hackathon = HackathonSerializer(read_only=True)
    team = TeamSerializer(read_only=True)
    submissions = HackathonStudentSubmissionSerializer(many=True, read_only=True)
    selected_domains = serializers.SerializerMethodField()

    def get_selected_domains(self, instance):
        return [{"id": domain.id, "name": domain.name} for domain in instance.selected_domains.all()]

    class Meta:
        model = HackathonRegistration
        fields = [
            "id", "user", "hackathon", "team_name", "team", "selected_domains",
            "payment_status", "registered_at", "submissions",
            "participant_name", "participant_year", "participant_branch", "participant_college",
        ]


class HackathonFeedbackQuestionSerializer(serializers.ModelSerializer):
    options = serializers.JSONField()

    class Meta:
        model = HackathonFeedbackQuestion
        fields = ["id", "text", "answer_type", "options", "is_required", "order"]


class HackathonFeedbackFormSerializer(serializers.ModelSerializer):
    questions = serializers.SerializerMethodField()

    class Meta:
        model = HackathonFeedbackForm
        fields = [
            "id", "hackathon", "bootcamp", "course", "title", "welcome_message", "status",
            "allow_resubmission", "published_at", "closed_at", "updated_at", "questions",
        ]

    def get_questions(self, instance):
        questions = instance.questions.filter(is_active=True)
        return HackathonFeedbackQuestionSerializer(questions, many=True).data


class HackathonFeedbackQuestionInputSerializer(serializers.Serializer):
    id = serializers.IntegerField(min_value=1, required=False)
    text = serializers.CharField(max_length=500, trim_whitespace=True)
    answer_type = serializers.ChoiceField(
        choices=HackathonFeedbackQuestion.AnswerType.choices
    )
    options = serializers.ListField(
        child=serializers.CharField(max_length=120, trim_whitespace=True),
        required=False,
        default=list,
        max_length=20,
    )
    is_required = serializers.BooleanField(default=True)
    order = serializers.IntegerField(min_value=0, required=False)

    def validate_text(self, value):
        if not value:
            raise serializers.ValidationError("Question text cannot be blank.")
        return value

    def validate(self, attrs):
        answer_type = attrs["answer_type"]
        options = [option.strip() for option in attrs["options"]]
        if answer_type in {
            HackathonFeedbackQuestion.AnswerType.SINGLE_CHOICE,
            HackathonFeedbackQuestion.AnswerType.MULTIPLE_CHOICE,
            HackathonFeedbackQuestion.AnswerType.DROPDOWN,
        }:
            normalized = [option.casefold() for option in options]
            if len(options) < 2:
                raise serializers.ValidationError(
                    {"options": "Add at least two answer options."}
                )
            if any(not option for option in options) or len(set(normalized)) != len(options):
                raise serializers.ValidationError(
                    {"options": "Options must be non-empty and unique."}
                )
        elif options:
            raise serializers.ValidationError(
                {"options": "Options are only used for choice questions."}
            )
        attrs["options"] = options
        return attrs


class HackathonFeedbackFormUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=180, required=False, trim_whitespace=True)
    welcome_message = serializers.CharField(
        max_length=500, required=False, allow_blank=True, trim_whitespace=True
    )
    allow_resubmission = serializers.BooleanField(required=False)
    questions = HackathonFeedbackQuestionInputSerializer(many=True, max_length=50)

    def validate_title(self, value):
        if not value:
            raise serializers.ValidationError("Enter a feedback form title.")
        return value

    def validate(self, attrs):
        question_ids = [
            question["id"] for question in attrs["questions"] if "id" in question
        ]
        if len(question_ids) != len(set(question_ids)):
            raise serializers.ValidationError(
                {"questions": "A question can only appear once in the form."}
            )
        return attrs


class HackathonFeedbackAnswerInputSerializer(serializers.Serializer):
    question_id = serializers.IntegerField(min_value=1)
    value = serializers.JSONField(required=False, allow_null=True, default=None)


class HackathonFeedbackSubmissionSerializer(serializers.Serializer):
    answers = HackathonFeedbackAnswerInputSerializer(many=True, max_length=50)


class MentoringSessionSerializer(ManagedFieldsMixin, serializers.ModelSerializer):
    class Meta:
        model = MentoringSession
        fields = ["id", "title", "description", "starts_at", "location", "is_published", "created_by", "created_at", "updated_at"]

    def validate(self, attrs):
        starts_at = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        if starts_at and starts_at <= timezone.now():
            raise serializers.ValidationError({"starts_at": "The session must be scheduled in the future."})
        return attrs


class MentoringRegistrationSerializer(serializers.ModelSerializer):
    session = MentoringSessionSerializer(read_only=True)
    user = PublicUserSerializer(read_only=True)

    class Meta:
        model = MentoringRegistration
        fields = ["id", "user", "session", "created_at"]


class AnnouncementSerializer(ManagedFieldsMixin, serializers.ModelSerializer):
    class Meta:
        model = Announcement
        fields = ["id", "title", "body", "hackathon", "is_published", "created_by", "created_at", "updated_at"]


class HackathonRegistrationCreateSerializer(serializers.Serializer):
    team_name = serializers.CharField(max_length=120)
    selected_domain_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, default=list
    )


class HackathonSubmissionCreateSerializer(serializers.Serializer):
    round_name = serializers.CharField(max_length=120)
    submission_url = serializers.URLField(required=False, allow_blank=True)
    submission_notes = serializers.CharField(required=False, allow_blank=True)
    project_description = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        return attrs


class HackathonSubmissionReviewSerializer(serializers.ModelSerializer):
    score_breakdown = serializers.JSONField(required=False)

    class Meta:
        model = HackathonSubmission
        fields = ["evaluation_status", "evaluation_notes", "evaluation_score", "score_breakdown", "is_resubmission_enabled"]

    def validate(self, attrs):
        score = attrs.get("evaluation_score", self.instance.evaluation_score)
        breakdown = attrs.get("score_breakdown", self.instance.score_breakdown or {})
        if score is not None:
            hackathon = self.instance.registration.hackathon
            round_config = next((r for r in hackathon.rounds if r.get("name") == self.instance.round_name), {})
            criteria = round_config.get("evaluation_criteria", [])
            maximum = sum(int(c.get("max_score", 0)) for c in criteria if str(c.get("max_score", "0")).isdigit())
            maximum = maximum or 100
            if score > maximum:
                raise serializers.ValidationError({"evaluation_score": "Score cannot exceed the configured round total ({}).".format(maximum)})
            if breakdown:
                limits = {c["name"]: int(c["max_score"]) for c in criteria if c.get("name") and str(c.get("max_score", "")).isdigit()}
                if not limits or set(breakdown) - set(limits):
                    raise serializers.ValidationError({"score_breakdown": "Use the configured evaluation criteria."})
                if set(breakdown) != set(limits):
                    raise serializers.ValidationError({"score_breakdown": "Enter a score for every configured criterion."})
                for name, value in breakdown.items():
                    if not isinstance(value, int) or value < 0 or value > limits[name]:
                        raise serializers.ValidationError({"score_breakdown": "Each criterion score must be within its configured limit."})
                if sum(breakdown.values()) != score:
                    raise serializers.ValidationError({"score_breakdown": "Criterion scores must add up to the total score."})
        return attrs


class TeamCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    selected_domain_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, default=list
    )


class TeamJoinSerializer(serializers.Serializer):
    invite_code = serializers.CharField(max_length=120, trim_whitespace=True)
    selected_domain_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, default=list
    )


class CertificateIssueSerializer(serializers.Serializer):
    registration_id = serializers.IntegerField()
    category = serializers.CharField(max_length=100)


