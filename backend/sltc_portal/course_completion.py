"""Verified module completion for the Courses module.

A module is completed only when every *published, required* task and test linked to it is
satisfied by the student. The rules reuse the existing assessment policy:

* a task counts once it has a valid submission (``submitted``, awaiting review) or is ``approved``;
  when the Lead asks for changes (``needs_changes``) it no longer counts until the student resubmits;
* a test counts once its single attempt has been submitted (a timed-out attempt is submitted for the
  student by ``finalize_if_expired``); tests have no pass mark, so the score does not gate completion;
* a module with no required activities can never be completed.

``recalculate`` evaluates modules for students and stores the result in ``CourseModuleCompletion``
(``verified_at``), so every view and report reads the same answer. Nothing here trusts a client flag.
"""

from django.db import IntegrityError, transaction
from django.utils import timezone

from .course_models import (
    CourseModule,
    CourseModuleCompletion,
    CourseTask,
    CourseTaskSubmission,
    CourseTest,
    CourseTestAttempt,
)

NO_ACTIVITIES_MESSAGE = (
    "No learning activities have been assigned to this module yet. "
    "Please wait for your Lead to publish the required activities."
)

MODULE_STATUSES = ("no_activities", "not_started", "in_progress", "submission_pending", "completed")

# Activity statuses that mean the student has not touched the activity yet.
UNTOUCHED = {"not_started", "not_open", "missed"}


def required_tasks(module_ids):
    return CourseTask.objects.filter(module_id__in=module_ids, is_published=True, is_required=True)


def required_tests(module_ids):
    return CourseTest.objects.filter(module_id__in=module_ids, is_published=True, is_required=True)


def task_activity(task, submission, now):
    """(status, counts_as_done) for one task and the student's submission, if any."""
    if submission:
        if submission.status == CourseTaskSubmission.Status.APPROVED:
            return "approved", True
        if submission.status == CourseTaskSubmission.Status.NEEDS_CHANGES:
            return "revision_required", False
        return "under_review", True
    if now > task.due_at and not task.allow_late:
        return "missed", False
    return "not_started", False


def test_activity(test, attempt, now):
    if attempt and attempt.submitted_at:
        return "completed", True
    if attempt:
        return "in_progress", False
    if now < test.opens_at:
        return "not_open", False
    if now > test.closes_at:
        return "missed", False
    return "not_started", False


def module_status(items):
    if not items:
        return "no_activities"
    if all(item["done"] for item in items):
        return "completed"
    if any(item["status"] == "revision_required" for item in items):
        return "submission_pending"
    if any(item["status"] not in UNTOUCHED for item in items):
        return "in_progress"
    return "not_started"


def latest(*values):
    present = [value for value in values if value]
    return max(present) if present else None


def evaluate(course, student_ids, module_ids=None, now=None):
    """Evaluate modules of ``course`` for ``student_ids``.

    Returns ``{(module_id, student_id): result}``; each result lists the module's required
    activities with the student's status for each, the counts, the module status and the
    student's last activity in the module.
    """
    from .course_views import finalize_if_expired  # the timer rules live with the test views

    now = now or timezone.now()
    student_ids = list(student_ids)
    modules = CourseModule.objects.filter(course=course)
    if module_ids is not None:
        modules = modules.filter(id__in=module_ids)
    module_ids = list(modules.values_list("id", flat=True))
    if not module_ids or not student_ids:
        return {}

    tasks = list(required_tasks(module_ids))
    tests = list(required_tests(module_ids))
    submissions = {
        (row.task_id, row.student_id): row
        for row in CourseTaskSubmission.objects.filter(task__in=tasks, student_id__in=student_ids)
    }
    attempts = {}
    for attempt in CourseTestAttempt.objects.filter(test__in=tests, student_id__in=student_ids).select_related("test"):
        finalize_if_expired(attempt, now)
        attempts[(attempt.test_id, attempt.student_id)] = attempt

    results = {}
    for module_id in module_ids:
        module_tasks = [task for task in tasks if task.module_id == module_id]
        module_tests = [test for test in tests if test.module_id == module_id]
        for student_id in student_ids:
            items = []
            last = None
            for task in module_tasks:
                submission = submissions.get((task.id, student_id))
                status, done = task_activity(task, submission, now)
                items.append({
                    "kind": "task", "id": task.id, "title": task.title, "status": status, "done": done,
                    "due_at": task.due_at, "max_score": task.max_score,
                    "score": submission.score if submission else None,
                    "submitted_at": submission.submitted_at if submission else None,
                })
                if submission:
                    last = latest(last, submission.submitted_at, submission.evaluated_at)
            for test in module_tests:
                attempt = attempts.get((test.id, student_id))
                status, done = test_activity(test, attempt, now)
                submitted = bool(attempt and attempt.submitted_at)
                items.append({
                    "kind": "test", "id": test.id, "title": test.title, "status": status, "done": done,
                    "due_at": test.closes_at, "opens_at": test.opens_at,
                    "max_score": attempt.max_score if submitted else test.total_marks,
                    "score": attempt.score if submitted else None,
                    "submitted_at": attempt.submitted_at if attempt else None,
                })
                if attempt:
                    last = latest(last, attempt.started_at, attempt.submitted_at)
            completed = sum(1 for item in items if item["done"])
            results[(module_id, student_id)] = {
                "module_id": module_id,
                "status": module_status(items),
                "required_total": len(items),
                "completed_count": completed,
                "pending_count": len(items) - completed,
                "task_total": len(module_tasks),
                "test_total": len(module_tests),
                "under_review": sum(1 for item in items if item["status"] == "under_review"),
                "items": items,
                "remaining": [item["title"] for item in items if not item["done"]],
                "message": NO_ACTIVITIES_MESSAGE if not items else "",
                "last_activity": last,
                "completed_at": None,
            }
    return results


def sync_completions(results, now=None):
    """Store each evaluated module's completion: set ``verified_at`` when it is completed and
    clear it when it is not. Rows are never deleted, so history from older versions stays."""
    if not results:
        return results
    now = now or timezone.now()
    module_ids = {module_id for module_id, _ in results}
    student_ids = {student_id for _, student_id in results}
    with transaction.atomic():
        rows = {
            (row.module_id, row.student_id): row
            for row in CourseModuleCompletion.objects.select_for_update().filter(
                module_id__in=module_ids, student_id__in=student_ids
            )
        }
        for key, result in results.items():
            row = rows.get(key)
            done = result["status"] == "completed"
            if done and row is None:
                try:
                    with transaction.atomic():
                        row = CourseModuleCompletion.objects.create(
                            module_id=key[0], student_id=key[1], verified_at=now
                        )
                except IntegrityError:  # created by a parallel request
                    row = CourseModuleCompletion.objects.get(module_id=key[0], student_id=key[1])
            if done and row.verified_at is None:
                row.verified_at = now
                row.save(update_fields=["verified_at"])
            elif not done and row is not None and row.verified_at is not None:
                row.verified_at = None
                row.save(update_fields=["verified_at"])
            result["completed_at"] = row.verified_at if done and row else None
            if done:
                result["last_activity"] = latest(result["last_activity"], row.verified_at)
    return results


def recalculate(course, student_ids, module_ids=None, now=None):
    """Evaluate and store module completion; returns the evaluation results."""
    now = now or timezone.now()
    return sync_completions(evaluate(course, student_ids, module_ids, now), now)


def affected_students(course, module_ids):
    """Everyone whose completion of these modules could change: eligible learners and anyone
    who already has a completion row, a submission or an attempt in them."""
    from .course_views import learner_queryset

    ids = set(learner_queryset(course).values_list("id", flat=True))
    ids |= set(CourseModuleCompletion.objects.filter(module_id__in=module_ids).values_list("student_id", flat=True))
    ids |= set(CourseTaskSubmission.objects.filter(task__module_id__in=module_ids).values_list("student_id", flat=True))
    ids |= set(CourseTestAttempt.objects.filter(test__module_id__in=module_ids).values_list("student_id", flat=True))
    return ids


def recalculate_modules(course, module_ids, now=None):
    """Re-check whole modules after a Lead changes their activities (publish, edit, move, delete)."""
    module_ids = [module_id for module_id in set(module_ids) if module_id]
    if not module_ids:
        return {}
    return recalculate(course, affected_students(course, module_ids), module_ids, now)
