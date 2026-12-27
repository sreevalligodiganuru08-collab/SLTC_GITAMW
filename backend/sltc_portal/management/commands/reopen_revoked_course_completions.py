"""Repair enrollments left "completed" by a course certificate that was later revoked.

Before the fix in views.reopen_course_completion, revoking a course certificate kept the learner
marked completed. This finds every completed enrollment whose course certificates are all revoked
and lists it. Nothing is changed unless --apply is given.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from sltc_portal.models import Certificate, Enrollment


class Command(BaseCommand):
    help = "List (or with --apply, reopen) completed course enrollments whose only certificates were revoked."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Set the listed enrollments back to ongoing.")

    def handle(self, *args, **options):
        stale = []
        for enrollment in Enrollment.objects.filter(status=Enrollment.Status.COMPLETED).select_related("user", "course"):
            certificates = Certificate.objects.filter(course_id=enrollment.course_id, recipient_id=enrollment.user_id)
            if certificates.exists() and not certificates.exclude(status=Certificate.Status.REVOKED).exists():
                stale.append(enrollment)
        for enrollment in stale:
            self.stdout.write("enrollment {} · {} · {}".format(enrollment.id, enrollment.user.username, enrollment.course.title))
        if not stale:
            self.stdout.write("No completed enrollments rest on revoked certificates only.")
            return
        if not options["apply"]:
            self.stdout.write("Dry run: {} enrollment(s) would be set back to ongoing. Re-run with --apply.".format(len(stale)))
            return
        with transaction.atomic():
            for enrollment in stale:
                enrollment.status = Enrollment.Status.ONGOING
                enrollment.save(update_fields=["status"])
        self.stdout.write(self.style.SUCCESS("Set {} enrollment(s) back to ongoing.".format(len(stale))))
