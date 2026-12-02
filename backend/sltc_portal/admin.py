from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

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
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("SLTC portal", {"fields": ("email", "full_name", "role")}),
    )
    list_display = ("username", "email", "full_name", "role", "is_staff")
    list_filter = ("role", "is_staff", "is_active")


admin.site.register(
    [Course, Enrollment, Bootcamp, BootcampRegistration, Hackathon,
     HackathonRegistration, HackathonSubmission, MentoringSession,
     MentoringRegistration, Announcement, Certificate, CertificateAudit]
)
