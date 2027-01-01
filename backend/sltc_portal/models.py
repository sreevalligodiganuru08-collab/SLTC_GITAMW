from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .fields import JSONTextField


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "student", "Student"
        LEAD = "lead", "Lead"

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=160)
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.STUDENT)
    position = models.CharField(max_length=80, blank=True)
    # Academic profile used by course access control. Students confirm it once;
    # afterwards only a Lead (or an administrator) can change it.
    branch = models.CharField(max_length=40, blank=True)
    year_of_study = models.PositiveSmallIntegerField(null=True, blank=True)
    roll_number = models.CharField(max_length=40, blank=True)

    def __str__(self):
        return self.username


class ManagedContent(models.Model):
    title = models.CharField(max_length=180)
    description = models.TextField()
    is_published = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="%(class)s_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["-created_at"]


class Course(ManagedContent):
    resources = JSONTextField(default=list, blank=True)
    short_description = models.CharField(max_length=240, blank=True)
    instructor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses_instructed",
    )
    # Empty lists mean the course is assigned to every branch / year.
    eligible_branches = JSONTextField(default=list, blank=True)
    eligible_years = JSONTextField(default=list, blank=True)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    banner = models.FileField(upload_to="courses/banners/", blank=True)
    timetable_published = models.BooleanField(default=False)
    chat_locked = models.BooleanField(default=False)

    def is_eligible(self, user):
        from .academics import matches_eligibility

        return matches_eligibility(user, self.eligible_branches, self.eligible_years)


class Enrollment(models.Model):
    class Status(models.TextChoices):
        ONGOING = "ongoing", "Ongoing"
        COMPLETED = "completed", "Completed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrollments")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ONGOING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "course"], name="unique_course_enrollment")
        ]
        ordering = ["-created_at"]


class Bootcamp(ManagedContent):
    short_description = models.CharField(max_length=240, blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    registration_opens_at = models.DateTimeField(null=True, blank=True)
    registration_deadline = models.DateTimeField(null=True, blank=True)
    banner = models.FileField(upload_to="bootcamps/banners/", blank=True)
    topics = JSONTextField(default=list, blank=True)
    agenda = JSONTextField(default=list, blank=True)
    instructor = models.CharField(max_length=160, blank=True)
    venue_or_mode = models.CharField(max_length=240, blank=True)
    eligibility = models.TextField(blank=True)
    eligible_departments = JSONTextField(default=list, blank=True)
    eligible_years = JSONTextField(default=list, blank=True)
    max_participants = models.PositiveIntegerField(null=True, blank=True)
    certificate_available = models.BooleanField(default=False)
    # Verified attendance needed for a certificate: this many sessions marked "counts for
    # certificate". Empty means every such session.
    min_sessions_for_certificate = models.PositiveSmallIntegerField(null=True, blank=True)

    def registration_open(self):
        now = timezone.now()
        starts_open = not self.registration_opens_at or self.registration_opens_at <= now
        not_closed = not self.registration_deadline or self.registration_deadline >= now
        return starts_open and not_closed


class BootcampRegistration(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    class AttendanceStatus(models.TextChoices):
        NOT_MARKED = "not_marked", "Not marked"
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    bootcamp = models.ForeignKey(
        Bootcamp, on_delete=models.CASCADE, related_name="registrations"
    )
    student_name = models.CharField(max_length=160, blank=True)
    college_id = models.CharField(max_length=80, blank=True)
    department = models.CharField(max_length=120, blank=True)
    year_of_study = models.CharField(max_length=40, blank=True)
    phone_number = models.CharField(max_length=30, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    attendance_status = models.CharField(max_length=12, choices=AttendanceStatus.choices, default=AttendanceStatus.NOT_MARKED)
    participation_status = models.CharField(max_length=30, blank=True)
    remarks = models.TextField(blank=True)
    certificate_eligible = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "bootcamp"], name="unique_bootcamp_registration"
            )
        ]
        ordering = ["-created_at"]


class BootcampFeedback(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    bootcamp = models.ForeignKey(Bootcamp, on_delete=models.CASCADE, related_name="feedback")
    overall_rating = models.PositiveSmallIntegerField()
    content_rating = models.PositiveSmallIntegerField()
    instructor_rating = models.PositiveSmallIntegerField()
    organization_rating = models.PositiveSmallIntegerField()
    comments = models.TextField(blank=True)
    suggestions = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "bootcamp"], name="unique_bootcamp_feedback")
        ]
        ordering = ["-created_at"]


class Hackathon(ManagedContent):
    short_description = models.CharField(max_length=240, blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    registration_opens_at = models.DateTimeField(null=True, blank=True)
    registration_deadline = models.DateTimeField(null=True, blank=True)
    problem_statement_reveal_at = models.DateTimeField(null=True, blank=True)
    theme = models.CharField(max_length=120, blank=True)
    domain_selection_mode = models.CharField(
        max_length=12, choices=(("single", "Single"), ("multiple", "Multiple")), default="single"
    )
    venue_or_mode = models.CharField(max_length=200, blank=True)
    banner = models.FileField(upload_to="hackathons/banners/", blank=True)
    eligibility = models.TextField(blank=True)
    participant_requirements = models.TextField(blank=True)
    prize_details = models.TextField(blank=True)
    rules = models.TextField(blank=True)
    min_team_size = models.PositiveSmallIntegerField(default=1)
    max_team_size = models.PositiveSmallIntegerField(default=5)
    allow_solo = models.BooleanField(default=True)
    allow_teams = models.BooleanField(default=True)
    registration_limit = models.PositiveIntegerField(null=True, blank=True)
    registration_fee_enabled = models.BooleanField(default=False)
    registration_fee_per_person = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    # Solo entries pay this when set; otherwise they pay the per-person fee (the original behaviour).
    solo_registration_fee = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    allow_team_changes_after_deadline = models.BooleanField(default=False)
    results_published = models.BooleanField(default=False)
    problem_statements = JSONTextField(default=list, blank=True)
    rounds = JSONTextField(default=list, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                check=Q(registration_fee_enabled=False)
                | Q(registration_fee_per_person__gt=0),
                name="hackathon_enabled_fee_positive",
            )
        ]

    def registration_open(self):
        now = timezone.now()
        return (
            (not self.registration_opens_at or self.registration_opens_at <= now)
            and (not self.registration_deadline or self.registration_deadline >= now)
        )


class HackathonDomain(models.Model):
    hackathon = models.ForeignKey(Hackathon, on_delete=models.CASCADE, related_name="domains")
    name = models.CharField(max_length=120)
    normalized_name = models.CharField(max_length=120, editable=False)
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["hackathon", "normalized_name"], name="unique_hackathon_domain_name"
            )
        ]

    def save(self, *args, **kwargs):
        self.name = self.name.strip()
        self.normalized_name = self.name.casefold()
        super().save(*args, **kwargs)


class ProblemStatement(models.Model):
    class Difficulty(models.TextChoices):
        BEGINNER = "beginner", "Beginner"
        INTERMEDIATE = "intermediate", "Intermediate"
        ADVANCED = "advanced", "Advanced"

    hackathon = models.ForeignKey(
        Hackathon, on_delete=models.CASCADE, related_name="problem_statement_records"
    )
    domain = models.ForeignKey(
        HackathonDomain, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="problem_statements",
    )
    title = models.CharField(max_length=180)
    category = models.CharField(max_length=100, blank=True)
    difficulty = models.CharField(
        max_length=16, choices=Difficulty.choices, default=Difficulty.INTERMEDIATE
    )
    description = models.TextField()
    constraints = models.TextField(blank=True)
    deliverables = models.TextField(blank=True)
    submission_requirements = models.TextField(blank=True)
    reference_file = models.FileField(upload_to="hackathons/references/", blank=True)
    is_published = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="problem_statements_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["hackathon", "title"], name="unique_hackathon_problem_title"
            )
        ]


class Team(models.Model):
    hackathon = models.ForeignKey(Hackathon, on_delete=models.CASCADE, related_name="teams")
    name = models.CharField(max_length=120)
    selected_domain = models.ForeignKey(
        HackathonDomain, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="selected_by_teams",
    )
    selected_problem_statement = models.ForeignKey(
        ProblemStatement, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="selected_by_teams",
    )
    class ParticipationType(models.TextChoices):
        SOLO = "solo", "Solo"
        TEAM = "team", "Team"

    leader = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="led_hackathon_teams"
    )
    # Every entry is a Team row; a solo participant's team has exactly one member.
    participation_type = models.CharField(
        max_length=8, choices=ParticipationType.choices, default=ParticipationType.TEAM
    )
    invite_code_digest = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["hackathon", "name"], name="unique_hackathon_team_name")
        ]


class TeamMembership(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="memberships")
    hackathon = models.ForeignKey(Hackathon, on_delete=models.CASCADE, related_name="team_memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="hackathon_memberships")
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["joined_at"]
        constraints = [
            models.UniqueConstraint(fields=["team", "user"], name="unique_team_member"),
            models.UniqueConstraint(fields=["hackathon", "user"], name="unique_hackathon_membership"),
        ]


class TeamInvitation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"  # created (a shareable code, or an email not sent yet)
        SENT = "sent", "Invitation sent"
        FAILED = "failed", "Sending failed"
        DECLINED = "declined", "Declined"
        REVOKED = "revoked", "Revoked"
        ACCEPTED = "accepted", "Accepted"

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="invitations")
    code_digest = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    # Blank for a shareable code; otherwise only the account with this email can use it.
    email = models.EmailField(blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    send_attempts = models.PositiveSmallIntegerField(default=0)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=200, blank=True, default="")
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="accepted_team_invitations",
    )
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class HackathonRegistration(models.Model):
    class PaymentStatus(models.TextChoices):
        AWAITING_PAYMENT = "awaiting_payment", "Awaiting payment"
        PAYMENT_PROCESSING = "payment_processing", "Payment processing"
        CONFIRMED = "confirmed", "Confirmed"
        PAYMENT_FAILED = "payment_failed", "Payment failed"
        PAYMENT_EXPIRED = "payment_expired", "Payment expired"
        REFUNDED = "refunded", "Refunded"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    hackathon = models.ForeignKey(
        Hackathon, on_delete=models.CASCADE, related_name="registrations"
    )
    team_name = models.CharField(max_length=120)
    team = models.ForeignKey(
        Team, on_delete=models.SET_NULL, null=True, blank=True, related_name="registrations"
    )
    selected_domains = models.ManyToManyField(
        HackathonDomain, blank=True, related_name="registrations"
    )
    payment_status = models.CharField(
        max_length=24, choices=PaymentStatus.choices, default=PaymentStatus.CONFIRMED,
        db_index=True,
    )
    # The participant's own details for this event (prefilled from the profile, not written back).
    participant_name = models.CharField(max_length=160, blank=True, default="")
    participant_year = models.CharField(max_length=12, blank=True, default="")
    participant_branch = models.CharField(max_length=80, blank=True, default="")
    participant_college = models.CharField(max_length=200, blank=True, default="")
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "hackathon"], name="unique_hackathon_registration"
            )
        ]
        ordering = ["-registered_at"]


class HackathonFeedbackForm(models.Model):
    """A dynamic feedback form for one event: a hackathon, a bootcamp or a course.

    The class and table keep their original hackathon names; exactly one of the three
    event links is set (enforced by a database check constraint).
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        CLOSED = "closed", "Closed"

    hackathon = models.OneToOneField(
        Hackathon, on_delete=models.CASCADE, related_name="feedback_form", null=True, blank=True
    )
    bootcamp = models.OneToOneField(
        Bootcamp, on_delete=models.CASCADE, related_name="feedback_form", null=True, blank=True
    )
    course = models.OneToOneField(
        Course, on_delete=models.CASCADE, related_name="feedback_form", null=True, blank=True
    )
    allow_resubmission = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="hackathon_feedback_forms_created",
    )
    title = models.CharField(max_length=180, default="Hackathon Feedback")
    welcome_message = models.CharField(
        max_length=500, default="Thank you for participating! Share your feedback to help us improve."
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    published_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.CheckConstraint(
                check=(
                    Q(hackathon__isnull=False, bootcamp__isnull=True, course__isnull=True)
                    | Q(hackathon__isnull=True, bootcamp__isnull=False, course__isnull=True)
                    | Q(hackathon__isnull=True, bootcamp__isnull=True, course__isnull=False)
                ),
                name="feedback_form_single_event",
            ),
        ]


class HackathonFeedbackQuestion(models.Model):
    class AnswerType(models.TextChoices):
        SHORT_ANSWER = "short_answer", "Short Answer"
        LONG_ANSWER = "long_answer", "Long Answer"
        SINGLE_CHOICE = "single_choice", "Single Choice"
        MULTIPLE_CHOICE = "multiple_choice", "Multiple Choice"
        DROPDOWN = "dropdown", "Dropdown"
        RATING = "rating", "Rating"
        YES_NO = "yes_no", "Yes/No"
        EMOJI_RATING = "emoji_rating", "Emoji Rating"

    form = models.ForeignKey(
        HackathonFeedbackForm, on_delete=models.CASCADE, related_name="questions"
    )
    text = models.CharField(max_length=500)
    answer_type = models.CharField(max_length=20, choices=AnswerType.choices)
    options = JSONTextField(default=list, blank=True)
    is_required = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "id"]
        indexes = [
            models.Index(fields=["form", "is_active", "order"], name="feedback_question_order_idx"),
        ]


class HackathonFeedbackResponse(models.Model):
    form = models.ForeignKey(
        HackathonFeedbackForm, on_delete=models.CASCADE, related_name="responses"
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="hackathon_feedback_responses",
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    # Set when a student edits their response on a form that allows resubmission.
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["form", "student"], name="unique_hackathon_feedback_response"
            ),
        ]


class HackathonFeedbackAnswer(models.Model):
    response = models.ForeignKey(
        HackathonFeedbackResponse, on_delete=models.CASCADE, related_name="answers"
    )
    question = models.ForeignKey(
        HackathonFeedbackQuestion, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="answers",
    )
    question_text_snapshot = models.CharField(max_length=500)
    answer_type_snapshot = models.CharField(max_length=20)
    options_snapshot = JSONTextField(default=list, blank=True)
    value = JSONTextField(null=True, blank=True)

    class Meta:
        ordering = ["question__order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["response", "question"], name="unique_feedback_answer_question"
            ),
        ]


class TeamPayment(models.Model):
    """One durable payment/order record per team; retries reuse its payable order."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        SUCCESSFUL = "successful", "Successful"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        REFUNDED = "refunded", "Refunded"

    hackathon = models.ForeignKey(
        Hackathon, on_delete=models.PROTECT, related_name="team_payments"
    )
    team = models.OneToOneField(
        Team, on_delete=models.PROTECT, related_name="payment"
    )
    paying_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="team_payments",
    )
    fee_per_person = models.DecimalField(max_digits=10, decimal_places=2)
    participant_count = models.PositiveSmallIntegerField()
    amount_paise = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, default="INR")
    razorpay_order_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    razorpay_payment_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    verified_reference = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    successful_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["hackathon", "status"], name="team_pay_hack_status_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                check=Q(participant_count__gte=1), name="team_payment_participants_positive"
            ),
            models.CheckConstraint(
                check=Q(amount_paise__gt=0), name="team_payment_amount_positive"
            ),
        ]


class RazorpayWebhookEvent(models.Model):
    """Unique provider event IDs make webhook retries safe to process idempotently."""

    event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=100)
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class TeamPaymentRefund(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSED = "processed", "Processed"
        FAILED = "failed", "Failed"

    payment = models.ForeignKey(
        TeamPayment, on_delete=models.PROTECT, related_name="refunds"
    )
    razorpay_refund_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    amount_paise = models.PositiveBigIntegerField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    reason = models.CharField(max_length=500, blank=True)
    initiated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                check=Q(amount_paise__gt=0), name="team_refund_amount_positive"
            ),
        ]


class HackathonSubmission(models.Model):
    class EvaluationStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        UNDER_REVIEW = "under_review", "Under review"
        REVIEWED = "reviewed", "Reviewed"
        ACCEPTED = "accepted", "Accepted"
        NEEDS_CHANGES = "needs_changes", "Needs changes"
        REJECTED = "rejected", "Rejected"
        RESUBMISSION_REQUIRED = "resubmission_required", "Resubmission required"

    registration = models.ForeignKey(
        HackathonRegistration,
        on_delete=models.CASCADE,
        related_name="submissions",
    )
    round_name = models.CharField(max_length=120)
    submission_url = models.URLField(blank=True)
    submission_notes = models.TextField(blank=True)
    project_description = models.TextField(blank=True)
    submission_data = JSONTextField(default=dict, blank=True)
    evaluation_status = models.CharField(
        max_length=24, choices=EvaluationStatus.choices, default=EvaluationStatus.PENDING
    )
    evaluation_notes = models.TextField(blank=True)
    evaluation_score = models.PositiveSmallIntegerField(null=True, blank=True)
    score_breakdown = JSONTextField(default=dict, blank=True)
    evaluated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="hackathon_evaluations",
    )
    is_resubmission_enabled = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["registration", "round_name"],
                name="unique_hackathon_round_submission",
            )
        ]
        ordering = ["-submitted_at"]


class SubmissionFile(models.Model):
    submission = models.ForeignKey(
        HackathonSubmission, on_delete=models.CASCADE, related_name="files"
    )
    file = models.FileField(upload_to="hackathons/submissions/")
    original_name = models.CharField(max_length=255)
    field_key = models.CharField(max_length=64, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    uploaded_at = models.DateTimeField(auto_now_add=True)


class EvaluationHistory(models.Model):
    submission = models.ForeignKey(
        HackathonSubmission, on_delete=models.CASCADE, related_name="evaluation_history"
    )
    evaluator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=24)
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    score_breakdown = JSONTextField(default=dict, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class NotificationQuerySet(models.QuerySet):
    """bulk_create skips post_save, so push delivery hooks in here as well (see push.py)."""

    def bulk_create(self, objs, *args, **kwargs):
        created = super().bulk_create(objs, *args, **kwargs)
        from .push import notifications_created

        notifications_created(created)
        return created


class HackathonNotification(models.Model):
    objects = NotificationQuerySet.as_manager()

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="hackathon_notifications"
    )
    hackathon = models.ForeignKey(
        Hackathon, on_delete=models.CASCADE, null=True, blank=True,
        related_name="notifications",
    )
    title = models.CharField(max_length=180)
    message = models.TextField()
    kind = models.CharField(max_length=32, default="update")
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class WebPushSubscription(models.Model):
    """A browser (phone or laptop) that agreed to receive pop-up notifications."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.TextField()
    endpoint_hash = models.CharField(max_length=64, unique=True)
    p256dh = models.CharField(max_length=255)
    auth = models.CharField(max_length=255)
    user_agent = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    failure_count = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return "Push device of {}".format(self.user_id)


class HackathonCertificate(models.Model):
    registration = models.ForeignKey(
        HackathonRegistration, on_delete=models.CASCADE, related_name="certificates"
    )
    certificate_id = models.CharField(max_length=40, unique=True)
    category = models.CharField(max_length=100)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["registration", "category"], name="unique_registration_certificate_category"
            )
        ]


class HackathonAuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    hackathon = models.ForeignKey(
        Hackathon, on_delete=models.CASCADE, null=True, blank=True, related_name="audit_events"
    )
    action = models.CharField(max_length=80)
    details = JSONTextField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Certificate(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        REVOKED = "revoked", "Revoked"

    certificate_id = models.CharField(max_length=40, unique=True)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="certificates",
    )
    hackathon = models.ForeignKey(
        Hackathon,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="certificates",
    )
    team = models.ForeignKey(
        Team,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="certificates",
    )
    # Course completion certificates keep their record (and verification) even
    # if the course itself is later deleted.
    course = models.ForeignKey(
        Course,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="certificates",
    )
    # Bootcamp participation certificates, like course ones, outlive the bootcamp record.
    bootcamp = models.ForeignKey(
        Bootcamp,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="certificates",
    )
    team_name = models.CharField(max_length=120, blank=True)
    award_position = models.CharField(max_length=120, blank=True)
    recipient_name = models.CharField(max_length=160)
    registration_number = models.CharField(max_length=80, blank=True)
    department = models.CharField(max_length=120, blank=True)
    college = models.CharField(max_length=180, blank=True)
    certificate_type = models.CharField(max_length=120)
    event_name = models.CharField(max_length=180)
    event_category = models.CharField(max_length=120, blank=True)
    event_description = models.TextField(blank=True)
    event_date = models.DateField(null=True, blank=True)
    completion_date = models.DateField(null=True, blank=True)
    issue_date = models.DateField(null=True, blank=True)
    # Hackathon certificates copy Hackathon.venue_or_mode (200) into this field; 240 also fits
    # Bootcamp.venue_or_mode, the widest venue field.
    event_mode = models.CharField(max_length=240, default="Offline")
    template = models.CharField(max_length=40, default="classic-gold")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    achievement_statement = models.TextField(blank=True)
    signatory_name = models.CharField(max_length=160, blank=True)
    signatory_designation = models.CharField(max_length=160, blank=True)
    second_signatory_name = models.CharField(max_length=160, blank=True)
    second_signatory_designation = models.CharField(max_length=160, blank=True)
    community_lead_signature = models.ImageField(upload_to="certificates/signatures/", blank=True)
    community_member_signature = models.ImageField(upload_to="certificates/signatures/", blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_certificates",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.TextField(blank=True)
    # Template engine (see certificate_render.py). Rows made before it existed keep
    # renderer="legacy" and print exactly as they always have.
    renderer = models.CharField(max_length=12, default="legacy")
    template_ref = models.ForeignKey(
        "CertificateTemplate", on_delete=models.PROTECT, null=True, blank=True, related_name="certificates",
    )
    template_version = models.PositiveIntegerField(null=True, blank=True)
    # The resolved design, frozen when the certificate is published; never edited afterwards.
    template_snapshot = JSONTextField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]


class CertificateSignatory(models.Model):
    """One signature block printed on a certificate (chosen in "Customize certificate").

    Certificates without rows keep the original two-signature layout from the
    signatory_* and community_*_signature fields above.
    """

    class Role(models.TextChoices):
        COMMUNITY_LEAD = "community_lead", "Community Lead"
        COMMUNITY_MEMBER = "community_member", "Community Member"
        HOD = "hod", "Head of the Department"
        FACULTY_COORDINATOR = "faculty_coordinator", "Faculty Coordinator"
        PRINCIPAL = "principal", "Principal"
        COURSE_INSTRUCTOR = "course_instructor", "Course Instructor"

    certificate = models.ForeignKey(Certificate, on_delete=models.CASCADE, related_name="signatories")
    role = models.CharField(max_length=24, choices=Role.choices)
    name = models.CharField(max_length=160, blank=True)
    designation = models.CharField(max_length=160)
    department = models.CharField(max_length=120, blank=True)
    signature = models.ImageField(upload_to="certificates/signatures/", blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.UniqueConstraint(fields=["certificate", "role"], name="certificate_signatory_unique_role"),
        ]

    def __str__(self):
        return "{} on {}".format(self.get_role_display(), self.certificate_id)


class CertificateAudit(models.Model):
    certificate = models.ForeignKey(
        Certificate, on_delete=models.CASCADE, related_name="audit_events"
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=40)
    details = JSONTextField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    class Meta:
        ordering = ["-created_at"]


class CertificateReferenceDesign(models.Model):
    """A Lead-uploaded certificate design (PDF, PNG or JPEG), kept byte-for-byte as uploaded.

    Never deleted while in use: "remove" archives it, so published certificates that froze it
    in their template snapshot can still be printed.
    """

    class Kind(models.TextChoices):
        PDF = "pdf", "PDF"
        IMAGE = "image", "Image"

    name = models.CharField(max_length=160)
    file = models.FileField(upload_to="certificates/references/")
    original_name = models.CharField(max_length=255)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    content_type = models.CharField(max_length=60)
    size_bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    width_pt = models.FloatField()
    height_pt = models.FloatField()
    is_archived = models.BooleanField(default=False)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="certificate_references")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def orientation(self):
        return "portrait" if self.height_pt > self.width_pt else "landscape"


class CertificateTemplate(models.Model):
    """A reusable certificate design shared by courses, bootcamps and hackathons."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    name = models.CharField(max_length=120)
    description = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)
    # Which issuing screens offer it: any of "course", "bootcamp", "hackathon".
    categories = JSONTextField(default=list, blank=True)
    # Layout, colours, fonts, borders and field positions; see certificate_render.normalize_design.
    design = JSONTextField(default=dict, blank=True)
    reference = models.ForeignKey(
        CertificateReferenceDesign, on_delete=models.PROTECT, null=True, blank=True, related_name="templates",
    )
    version = models.PositiveIntegerField(default=1)
    duplicated_from = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="copies")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="certificate_templates")
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return "{} (v{})".format(self.name, self.version)


class MentoringSession(ManagedContent):
    starts_at = models.DateTimeField()
    location = models.CharField(max_length=180, blank=True)


class MentoringRegistration(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    session = models.ForeignKey(
        MentoringSession, on_delete=models.CASCADE, related_name="registrations"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "session"], name="unique_mentoring_registration"
            )
        ]
        ordering = ["-created_at"]


class Announcement(models.Model):
    title = models.CharField(max_length=180)
    body = models.TextField()
    is_published = models.BooleanField(default=False)
    hackathon = models.ForeignKey(
        Hackathon, on_delete=models.CASCADE, null=True, blank=True,
        related_name="announcements",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="announcements"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]



# The Courses module keeps its models in a separate file; importing them here
# registers them with Django (migrations, admin, relations).
from .course_models import (  # noqa: E402,F401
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

# QR attendance for bootcamps lives in its own file, registered the same way.
from .attendance_models import (  # noqa: E402,F401
    BootcampAttendance,
    BootcampAttendanceCredential,
    BootcampAttendanceLog,
    BootcampAttendanceSession,
    BootcampQuizAttempt,
    BootcampQuizQuestion,
    BootcampSessionPass,
)
