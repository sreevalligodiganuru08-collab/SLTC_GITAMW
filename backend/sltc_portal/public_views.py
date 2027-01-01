"""Public, read-only highlights for the homepage guide (GITA).

GET /api/public/highlights/ lists published courses, bootcamps and hackathons that are ongoing
or upcoming, with only the details a visitor needs to decide to sign in: title, a short summary,
dates, the phase and whether registration is open. No registrations, people, files, fees beyond
the advertised per-person amount, or unpublished content are exposed. Registering still happens
in the portal, behind sign-in, with every existing check.
"""
from django.db.models import Q
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from .models import Bootcamp, BootcampRegistration, Course, Hackathon, Team

PER_KIND = 4
SUMMARY_LIMIT = 180


class PublicHighlightsThrottle(AnonRateThrottle):
    rate = "60/minute"


def summary(item):
    text = (getattr(item, "short_description", "") or item.description or "").strip()
    text = " ".join(text.split())
    if len(text) <= SUMMARY_LIMIT:
        return text
    return text[: SUMMARY_LIMIT - 1].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def timed_phase(item, now):
    if item.starts_at <= now <= item.ends_at:
        return "ongoing"
    return "upcoming"


def bootcamp_entry(bootcamp, now):
    open_now = bootcamp.registration_open()
    full = False
    if open_now and bootcamp.max_participants:
        approved = BootcampRegistration.objects.filter(
            bootcamp=bootcamp, status=BootcampRegistration.Status.APPROVED,
        ).count()
        full = approved >= bootcamp.max_participants
    return {
        "kind": "bootcamp",
        "id": bootcamp.id,
        "title": bootcamp.title,
        "summary": summary(bootcamp),
        "starts": bootcamp.starts_at.isoformat(),
        "ends": bootcamp.ends_at.isoformat(),
        "phase": timed_phase(bootcamp, now),
        "registration_open": open_now and not full,
        "registration_full": full,
        "registration_deadline": bootcamp.registration_deadline.isoformat() if bootcamp.registration_deadline else None,
        "venue_or_mode": bootcamp.venue_or_mode,
    }


def hackathon_entry(hackathon, now):
    accepting = hackathon.allow_teams or hackathon.allow_solo
    open_now = accepting and hackathon.registration_open()
    full = False
    if open_now and hackathon.registration_limit:
        full = Team.objects.filter(hackathon=hackathon).count() >= hackathon.registration_limit
    return {
        "kind": "hackathon",
        "id": hackathon.id,
        "title": hackathon.title,
        "summary": summary(hackathon),
        "starts": hackathon.starts_at.isoformat(),
        "ends": hackathon.ends_at.isoformat(),
        "phase": timed_phase(hackathon, now),
        "registration_open": open_now and not full,
        "registration_full": full,
        "registration_deadline": hackathon.registration_deadline.isoformat() if hackathon.registration_deadline else None,
        "venue_or_mode": hackathon.venue_or_mode,
        "theme": hackathon.theme,
        "team_size": {"min": hackathon.min_team_size, "max": hackathon.max_team_size} if hackathon.allow_teams else None,
        "solo_allowed": hackathon.allow_solo,
        "fee_per_person": str(hackathon.registration_fee_per_person) if hackathon.registration_fee_enabled else None,
    }


def course_entry(course, today):
    upcoming = bool(course.starts_on and course.starts_on > today)
    return {
        "kind": "course",
        "id": course.id,
        "title": course.title,
        "summary": summary(course),
        "starts": course.starts_on.isoformat() if course.starts_on else None,
        "ends": course.ends_on.isoformat() if course.ends_on else None,
        "phase": "upcoming" if upcoming else "ongoing",
        # Courses are assigned by branch and year; students enroll from the portal.
        "registration_open": None,
        "registration_full": False,
    }


def ordered(entries):
    # Ongoing first, then the soonest start.
    return sorted(entries, key=lambda e: (e["phase"] != "ongoing", e["starts"] or ""))


class PublicHighlightsView(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = [PublicHighlightsThrottle]

    def get(self, request):
        now = timezone.now()
        today = timezone.localdate()
        bootcamps = Bootcamp.objects.filter(is_published=True, ends_at__gte=now).order_by("starts_at")[:PER_KIND]
        hackathons = Hackathon.objects.filter(is_published=True, ends_at__gte=now).order_by("starts_at")[:PER_KIND]
        courses = Course.objects.filter(
            Q(ends_on__isnull=True) | Q(ends_on__gte=today), is_published=True,
        ).order_by("starts_on", "-created_at")[:PER_KIND]
        response = Response({
            "generated_at": now.isoformat(),
            "courses": ordered([course_entry(course, today) for course in courses]),
            "bootcamps": ordered([bootcamp_entry(bootcamp, now) for bootcamp in bootcamps]),
            "hackathons": ordered([hackathon_entry(hackathon, now) for hackathon in hackathons]),
        })
        response["Cache-Control"] = "public, max-age=120"
        return response
