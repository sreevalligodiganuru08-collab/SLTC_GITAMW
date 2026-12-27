"""Turns portal activity into notifications for students and leads.

Hooks on the records themselves (post_save), so an update is announced whichever
screen or API made it. Every notification is a HackathonNotification row: it shows
in the recipient's bell and, through push.py, pops up on their subscribed devices.

``kind`` is "<section>:<event>" (for example "bootcamp:approved"): the section picks
the portal tab a tap opens and the event picks the pop-up mood (see push.py).

Rules:
- the person who caused an update is never notified about it;
- notifying must never break the action itself (errors are logged, not raised);
- fixture loading (raw saves) is ignored.
"""
import logging

from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.utils import timezone

logger = logging.getLogger(__name__)

# Fields whose old value we need to spot a change (read in pre_save).
WATCHED = {
    "Course": ["is_published", "timetable_published"],
    "Bootcamp": ["is_published", "starts_at", "venue_or_mode"],
    "Hackathon": ["is_published"],
    "MentoringSession": ["is_published", "starts_at", "location"],
    "Enrollment": ["status"],
    "BootcampRegistration": ["status"],
    "TeamPayment": ["status"],
    "HackathonFeedbackForm": ["status"],
    "CourseTest": ["is_published"],
    "CourseTask": ["is_published"],
    "CourseTaskSubmission": ["status"],
    "BootcampAttendanceSession": ["quiz_status", "status"],
    "Announcement": ["is_published"],
}


# --------------------------------------------------------------------- helpers

def notify(user_ids, title, message, kind, hackathon_id=None, exclude=()):
    """Create one notification per user (deduplicated); never raises."""
    from .models import HackathonNotification

    recipients = {uid for uid in user_ids if uid} - {uid for uid in exclude if uid}
    if not recipients:
        return 0
    try:
        with transaction.atomic():
            HackathonNotification.objects.bulk_create([
                HackathonNotification(
                    recipient_id=uid, hackathon_id=hackathon_id,
                    title=title[:180], message=message, kind=kind[:32],
                ) for uid in sorted(recipients)
            ], batch_size=500)
    except Exception:
        logger.exception("Could not create %s notifications", kind)
        return 0
    return len(recipients)


def when(value):
    if not value:
        return ""
    if hasattr(value, "tzinfo"):
        value = timezone.localtime(value) if timezone.is_aware(value) else value
        return value.strftime("%d %b, %I:%M %p").lstrip("0")
    return value.strftime("%d %b %Y").lstrip("0")


def before(instance, field):
    return (getattr(instance, "_sltc_before", None) or {}).get(field)


def became(instance, created, field, value):
    """True when the field now equals value and did not before (or the row is new)."""
    if getattr(instance, field) != value:
        return False
    return created or before(instance, field) != value


def changed(instance, created, field):
    return not created and getattr(instance, "_sltc_before", None) is not None and before(instance, field) != getattr(instance, field)


def name_of(user):
    return (getattr(user, "full_name", "") or getattr(user, "username", "") or "A student").strip()


def students():
    from .models import User

    return User.objects.filter(role=User.Role.STUDENT, is_active=True).values_list("id", flat=True)


def leads():
    from .models import User

    return User.objects.filter(role=User.Role.LEAD, is_active=True).values_list("id", flat=True)


def course_owners(course):
    return {course.created_by_id, course.instructor_id}


def course_learners(course):
    return set(course.enrollments.values_list("user_id", flat=True))


def bootcamp_participants(bootcamp, approved_only=False):
    from .models import BootcampRegistration

    rows = bootcamp.registrations.all()
    if approved_only:
        rows = rows.filter(status=BootcampRegistration.Status.APPROVED)
    else:
        rows = rows.exclude(status=BootcampRegistration.Status.REJECTED)
    return set(rows.values_list("user_id", flat=True))


def team_member_ids(team):
    return set(team.memberships.values_list("user_id", flat=True)) | {team.leader_id}


def safely(handler):
    def wrapper(sender, instance, created=False, raw=False, **kwargs):
        if raw:
            return
        try:
            handler(instance, created)
        except Exception:
            logger.exception("Notification hook %s failed", handler.__name__)
    wrapper.__name__ = handler.__name__
    return wrapper


def remember_before(sender, instance, raw=False, **kwargs):
    if raw or not instance.pk:
        return
    try:
        instance._sltc_before = sender._default_manager.filter(pk=instance.pk).values(*WATCHED[sender.__name__]).first()
    except Exception:
        instance._sltc_before = None


# ---------------------------------------------------------------- new content

@safely
def course_saved(course, created):
    if became(course, created, "is_published", True):
        from .models import User

        eligible = [
            user.id for user in User.objects.filter(role=User.Role.STUDENT, is_active=True)
            if course.is_eligible(user)
        ]
        notify(eligible, "New course: {}".format(course.title),
               course.short_description or "A new course is open for you. Take a look and enrol.",
               "course:published", exclude=course_owners(course))
    if course.is_published and became(course, created, "timetable_published", True):
        notify(course_learners(course), "Timetable published: {}".format(course.title),
               "Your class timetable is ready. Plan your week!", "course:timetable")


@safely
def bootcamp_saved(bootcamp, created):
    if became(bootcamp, created, "is_published", True):
        deadline = " Register by {}.".format(when(bootcamp.registration_deadline)) if bootcamp.registration_deadline else ""
        notify(students(), "New bootcamp: {}".format(bootcamp.title),
               "{}{}".format(bootcamp.short_description or "Starts {}.".format(when(bootcamp.starts_at)), deadline),
               "bootcamp:published", exclude={bootcamp.created_by_id})
    elif bootcamp.is_published and (changed(bootcamp, created, "starts_at") or changed(bootcamp, created, "venue_or_mode")):
        notify(bootcamp_participants(bootcamp), "{} schedule updated".format(bootcamp.title),
               "Now on {}{}.".format(when(bootcamp.starts_at), " at {}".format(bootcamp.venue_or_mode) if bootcamp.venue_or_mode else ""),
               "bootcamp:schedule")


@safely
def hackathon_saved(hackathon, created):
    if became(hackathon, created, "is_published", True):
        deadline = " Register by {}.".format(when(hackathon.registration_deadline)) if hackathon.registration_deadline else ""
        notify(students(), "New hackathon: {}".format(hackathon.title),
               "{}{}".format(hackathon.short_description or hackathon.theme or "Form your team and get building!", deadline),
               "hackathon:published", hackathon_id=hackathon.id, exclude={hackathon.created_by_id})


@safely
def mentoring_saved(session, created):
    if became(session, created, "is_published", True):
        notify(students(), "New mentoring session: {}".format(session.title),
               "On {}{}.".format(when(session.starts_at), " at {}".format(session.location) if session.location else ""),
               "mentoring:published", exclude={session.created_by_id})
    elif session.is_published and (changed(session, created, "starts_at") or changed(session, created, "location")):
        notify(session.registrations.values_list("user_id", flat=True), "{} moved".format(session.title),
               "Now on {}{}.".format(when(session.starts_at), " at {}".format(session.location) if session.location else ""),
               "mentoring:schedule")


@safely
def announcement_saved(announcement, created):
    # Students are notified by the announcement views; this tells the other leads.
    if became(announcement, created, "is_published", True):
        notify(leads(), announcement.title, announcement.body, "announcement:published",
               hackathon_id=announcement.hackathon_id, exclude={announcement.created_by_id})


# ------------------------------------------------------- registrations & status

@safely
def bootcamp_registration_saved(registration, created):
    from .models import BootcampRegistration

    bootcamp = registration.bootcamp
    status = registration.status
    if created:
        notify([bootcamp.created_by_id], "New bootcamp registration",
               "{} registered for {}.".format(registration.student_name or name_of(registration.user), bootcamp.title),
               "bootcamp:new_registration", exclude={registration.user_id})
        if status == BootcampRegistration.Status.APPROVED:
            notify([registration.user_id], "You're in: {}".format(bootcamp.title),
                   "Your registration is approved. See you on {}!".format(when(bootcamp.starts_at)), "bootcamp:approved")
        else:
            notify([registration.user_id], "Registration received: {}".format(bootcamp.title),
                   "We'll let you know as soon as a lead reviews it.", "bootcamp:registered")
        return
    if became(registration, created, "status", BootcampRegistration.Status.APPROVED):
        notify([registration.user_id], "You're in: {}".format(bootcamp.title),
               "Your registration is approved. See you on {}!".format(when(bootcamp.starts_at)), "bootcamp:approved")
    elif became(registration, created, "status", BootcampRegistration.Status.REJECTED):
        notify([registration.user_id], "Bootcamp registration update",
               "Your registration for {} was not approved this time.".format(bootcamp.title), "bootcamp:rejected")


@safely
def enrollment_saved(enrollment, created):
    from .models import Enrollment

    course = enrollment.course
    if created:
        notify([enrollment.user_id], "Enrolled: {}".format(course.title),
               "You're all set. Your course materials, classes and tasks are waiting.", "course:enrolled")
        notify(course_owners(course), "New course enrolment",
               "{} enrolled in {}.".format(name_of(enrollment.user), course.title),
               "course:new_enrollment", exclude={enrollment.user_id})
    elif became(enrollment, created, "status", Enrollment.Status.COMPLETED):
        notify([enrollment.user_id], "Course completed: {}".format(course.title),
               "Brilliant work finishing the course!", "course:completed")


@safely
def hackathon_registration_saved(registration, created):
    if created:
        hackathon = registration.hackathon
        notify([hackathon.created_by_id], "New hackathon registration",
               "{} registered for {} (team {}).".format(name_of(registration.user), hackathon.title, registration.team_name),
               "hackathon:new_registration", hackathon_id=hackathon.id, exclude={registration.user_id})


@safely
def team_payment_saved(payment, created):
    from .models import TeamPayment

    if created:
        return
    hackathon = payment.hackathon
    amount = "₹{:,.2f}".format(payment.amount_paise / 100)
    if became(payment, created, "status", TeamPayment.Status.SUCCESSFUL):
        notify(team_member_ids(payment.team), "Payment received",
               "{} paid for team {} in {}. Your registration is confirmed!".format(amount, payment.team.name, hackathon.title),
               "hackathon:payment", hackathon_id=hackathon.id)
        notify([hackathon.created_by_id], "Team payment received",
               "Team {} paid {} for {}.".format(payment.team.name, amount, hackathon.title),
               "hackathon:payment", hackathon_id=hackathon.id)
    elif became(payment, created, "status", TeamPayment.Status.FAILED):
        notify([payment.paying_user_id], "Payment failed",
               "The payment for team {} in {} didn't go through. You can try again from Hackathons.".format(payment.team.name, hackathon.title),
               "hackathon:payment_failed", hackathon_id=hackathon.id)
    elif became(payment, created, "status", TeamPayment.Status.REFUNDED):
        notify(team_member_ids(payment.team), "Payment refunded",
               "{} for team {} in {} has been refunded.".format(amount, payment.team.name, hackathon.title),
               "hackathon:refund", hackathon_id=hackathon.id)


@safely
def hackathon_submission_saved(submission, created):
    if created:
        registration = submission.registration
        hackathon = registration.hackathon
        notify([hackathon.created_by_id], "New submission: {}".format(submission.round_name),
               "Team {} submitted for {} in {}.".format(registration.team_name, submission.round_name, hackathon.title),
               "hackathon:submission", hackathon_id=hackathon.id, exclude={registration.user_id})


@safely
def mentoring_registration_saved(registration, created):
    if created:
        session = registration.session
        notify([registration.user_id], "Registered: {}".format(session.title),
               "See you on {}{}.".format(when(session.starts_at), " at {}".format(session.location) if session.location else ""),
               "mentoring:registered")
        notify([session.created_by_id], "New mentoring registration",
               "{} registered for {}.".format(name_of(registration.user), session.title),
               "mentoring:new_registration", exclude={registration.user_id})


# --------------------------------------------------------------------- courses

@safely
def course_material_saved(material, created):
    course = material.course
    if created and course.is_published:
        notify(course_learners(course), "New material: {}".format(material.title),
               "Fresh material was added to {}.".format(course.title), "course:material",
               exclude={material.uploaded_by_id})


@safely
def course_slot_saved(slot, created):
    course = slot.course
    if course.timetable_published:
        notify(course_learners(course), "Timetable updated: {}".format(course.title),
               "{} {} - {}{}.".format(slot.get_day_of_week_display(), slot.starts_at.strftime("%I:%M %p").lstrip("0"),
                                     slot.ends_at.strftime("%I:%M %p").lstrip("0"),
                                     " at {}".format(slot.location) if slot.location else ""),
               "course:timetable")


@safely
def course_test_saved(test, created):
    if became(test, created, "is_published", True):
        notify(course_learners(test.course), "New test: {}".format(test.title),
               "{} opens {} ({} minutes).".format(test.course.title, when(test.opens_at), test.duration_minutes),
               "course:test", exclude={test.created_by_id})


@safely
def course_task_saved(task, created):
    if became(task, created, "is_published", True):
        notify(course_learners(task.course), "New task: {}".format(task.title),
               "Submit by {} in {}.".format(when(task.due_at), task.course.title),
               "course:task", exclude={task.created_by_id})


@safely
def course_task_submission_saved(submission, created):
    from .course_models import CourseTaskSubmission

    task = submission.task
    if created:
        notify(course_owners(task.course), "New task submission",
               "{} submitted {} in {}.".format(name_of(submission.student), task.title, task.course.title),
               "course:submission", exclude={submission.student_id})
    elif became(submission, created, "status", CourseTaskSubmission.Status.APPROVED):
        score = " Score: {}/{}.".format(submission.score, task.max_score) if submission.score is not None else ""
        notify([submission.student_id], "Task approved: {}".format(task.title),
               "Nice work!{}".format(score), "course:task_approved")
    elif became(submission, created, "status", CourseTaskSubmission.Status.NEEDS_CHANGES):
        notify([submission.student_id], "Changes requested: {}".format(task.title),
               submission.feedback or "Your reviewer left a few suggestions. Update and resubmit.",
               "course:needs_changes")


@safely
def course_chat_saved(message, created):
    if not created or message.is_deleted:
        return
    course = message.course
    author = message.author
    snippet = (message.body or "").strip()
    snippet = snippet if len(snippet) <= 140 else snippet[:139] + "…"
    if message.parent_id:
        notify([message.parent.author_id], "New reply in {}".format(course.title),
               "{}: {}".format(name_of(author), snippet), "course:reply", exclude={author.id})
    elif message.is_doubt:
        notify(course_owners(course), "New doubt in {}".format(course.title),
               "{}: {}".format(name_of(author), snippet), "course:doubt", exclude={author.id})
    elif author.id in course_owners(course):
        notify(course_learners(course), "Message from your instructor",
               "{} in {}: {}".format(name_of(author), course.title, snippet), "course:message", exclude={author.id})


@safely
def course_feedback_saved(feedback, created):
    if created:
        course = feedback.course
        notify(course_owners(course), "New course feedback",
               "{} rated {} {}/5.".format(name_of(feedback.student), course.title, feedback.rating),
               "course:response", exclude={feedback.student_id})


# ------------------------------------------------------- bootcamp attendance

@safely
def attendance_session_saved(session, created):
    bootcamp = session.bootcamp
    if created and session.status == "open":
        notify(bootcamp_participants(bootcamp, approved_only=True), "Attendance is open: {}".format(session.title),
               "Scan the session QR in {} now to mark yourself present.".format(bootcamp.title),
               "bootcamp:attendance", exclude={session.created_by_id})
    if became(session, created, "quiz_status", "published"):
        notify(bootcamp_participants(bootcamp, approved_only=True), "Quiz is live: {}".format(session.title),
               "Take the session quiz in {} before it closes.".format(bootcamp.title),
               "bootcamp:quiz", exclude={session.created_by_id})


@safely
def bootcamp_feedback_saved(feedback, created):
    if created:
        bootcamp = feedback.bootcamp
        notify([bootcamp.created_by_id], "New bootcamp feedback",
               "{} rated {} {}/5.".format(name_of(feedback.user), bootcamp.title, feedback.overall_rating),
               "bootcamp:response", exclude={feedback.user_id})


# --------------------------------------------------------------------- feedback

def feedback_event(form):
    if form.hackathon_id:
        from .models import HackathonRegistration

        hackathon = form.hackathon
        people = set(HackathonRegistration.objects.filter(hackathon=hackathon).values_list("user_id", flat=True))
        return "hackathon", hackathon.title, people, {hackathon.created_by_id}, hackathon.id
    if form.bootcamp_id:
        bootcamp = form.bootcamp
        return "bootcamp", bootcamp.title, bootcamp_participants(bootcamp, approved_only=True), {bootcamp.created_by_id}, None
    course = form.course
    return "course", course.title, course_learners(course), course_owners(course), None


@safely
def feedback_form_saved(form, created):
    if became(form, created, "status", "published"):
        section, title, people, owners, hackathon_id = feedback_event(form)
        notify(people, "Share your feedback: {}".format(title),
               form.welcome_message or "Tell us how it went - it takes a minute.",
               "{}:feedback".format(section), hackathon_id=hackathon_id, exclude=owners)


@safely
def feedback_response_saved(response, created):
    if created:
        form = response.form
        section, title, _, owners, hackathon_id = feedback_event(form)
        notify(owners | {form.created_by_id}, "New feedback response",
               "{} shared feedback on {}.".format(name_of(response.student), title),
               "{}:response".format(section), hackathon_id=hackathon_id, exclude={response.student_id})


HANDLERS = {
    "Course": course_saved,
    "Bootcamp": bootcamp_saved,
    "Hackathon": hackathon_saved,
    "MentoringSession": mentoring_saved,
    "Announcement": announcement_saved,
    "BootcampRegistration": bootcamp_registration_saved,
    "Enrollment": enrollment_saved,
    "HackathonRegistration": hackathon_registration_saved,
    "TeamPayment": team_payment_saved,
    "HackathonSubmission": hackathon_submission_saved,
    "MentoringRegistration": mentoring_registration_saved,
    "CourseMaterial": course_material_saved,
    "CourseClassSlot": course_slot_saved,
    "CourseTest": course_test_saved,
    "CourseTask": course_task_saved,
    "CourseTaskSubmission": course_task_submission_saved,
    "CourseChatMessage": course_chat_saved,
    "CourseFeedback": course_feedback_saved,
    "BootcampAttendanceSession": attendance_session_saved,
    "BootcampFeedback": bootcamp_feedback_saved,
    "HackathonFeedbackForm": feedback_form_saved,
    "HackathonFeedbackResponse": feedback_response_saved,
}


def connect():
    for model_name, handler in HANDLERS.items():
        sender = "sltc_portal.{}".format(model_name)
        if model_name in WATCHED:
            pre_save.connect(remember_before, sender=sender, dispatch_uid="sltc-before-{}".format(model_name))
        post_save.connect(handler, sender=sender, dispatch_uid="sltc-notify-{}".format(model_name))
