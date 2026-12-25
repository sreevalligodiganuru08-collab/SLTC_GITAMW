from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .attendance_models import (
    BootcampAttendance,
    BootcampAttendanceCredential,
    BootcampAttendanceLog,
    BootcampAttendanceSession,
    BootcampQuizAttempt,
    BootcampQuizQuestion,
    BootcampSessionPass,
)
from .course_models import (
    CourseChatMessage,
    CourseClassSlot,
    CourseFeedback,
    CourseMaterial,
    CourseModule,
    CourseTask,
    CourseTaskSubmission,
    CourseTest,
    CourseTestAttempt,
)
from .models import (
    Announcement,
    Bootcamp,
    BootcampRegistration,
    Course,
    Enrollment,
    Hackathon,
    HackathonRegistration,
    HackathonSubmission,
    MentoringRegistration,
    MentoringSession,
    Certificate,
    CertificateAudit,
    User,
)


@admin.register(User)
class PortalUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("SLTC portal", {"fields": ("full_name", "role")}),
        ("Academic profile (course access)", {"fields": ("branch", "year_of_study", "roll_number")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("SLTC portal", {"fields": ("email", "full_name", "role")}),
    )
    list_display = ("username", "email", "full_name", "role", "branch", "year_of_study", "is_staff")
    list_filter = ("role", "branch", "year_of_study", "is_staff", "is_active")


admin.site.register(
    [Course, Enrollment, Bootcamp, BootcampRegistration, Hackathon,
     HackathonRegistration, HackathonSubmission, MentoringSession,
     MentoringRegistration, Announcement, Certificate, CertificateAudit]
)

admin.site.register(
    [CourseModule, CourseMaterial, CourseClassSlot, CourseChatMessage, CourseTest,
     CourseTestAttempt, CourseTask, CourseTaskSubmission, CourseFeedback]
)


@admin.register(BootcampAttendanceSession)
class BootcampAttendanceSessionAdmin(admin.ModelAdmin):
    list_display = ("title", "bootcamp", "session_date", "status", "created_by")
    list_filter = ("status",)


@admin.register(BootcampAttendance)
class BootcampAttendanceAdmin(admin.ModelAdmin):
    list_display = ("registration", "session", "status", "method", "marked_by", "marked_at")
    list_filter = ("status", "method")


@admin.register(BootcampAttendanceCredential)
class BootcampAttendanceCredentialAdmin(admin.ModelAdmin):
    # The nonce and hash are hidden: with the server key they would reproduce the pass.
    list_display = ("registration", "status", "created_at", "revoked_at")
    list_filter = ("status",)
    exclude = ("nonce", "token_hash")
    readonly_fields = ("registration", "created_at", "updated_at")


@admin.register(BootcampSessionPass)
class BootcampSessionPassAdmin(admin.ModelAdmin):
    # The nonce and hash are hidden: with the server key they would reproduce the pass.
    list_display = ("registration", "session", "status", "joined_at", "used_at")
    list_filter = ("status",)
    exclude = ("nonce", "token_hash")
    readonly_fields = ("session", "registration", "joined_at", "issued_at", "expires_at", "used_at")


@admin.register(BootcampQuizQuestion)
class BootcampQuizQuestionAdmin(admin.ModelAdmin):
    list_display = ("session", "kind", "text", "points", "position")


@admin.register(BootcampQuizAttempt)
class BootcampQuizAttemptAdmin(admin.ModelAdmin):
    list_display = ("registration", "session", "attempt_number", "status", "percentage", "passed")
    list_filter = ("status", "passed")


@admin.register(BootcampAttendanceLog)
class BootcampAttendanceLogAdmin(admin.ModelAdmin):
    list_display = ("action", "bootcamp", "session", "registration", "actor", "created_at")
    list_filter = ("action",)
