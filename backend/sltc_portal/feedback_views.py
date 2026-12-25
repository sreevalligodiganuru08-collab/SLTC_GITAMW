"""One dynamic feedback-form system for hackathons, bootcamps and courses.

Every URL carries an event ``kind`` ("hackathons", "bootcamps" or "courses") and the event's
primary key. A FeedbackTarget resolves who may manage the form, who may answer it, and which
participants the lead sees in the response list. The forms, questions, responses and answers
use the original Hackathon* feedback models (see HackathonFeedbackForm).
"""

import csv

from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .course_views import check_course_access, learner_queryset
from .models import (
    Bootcamp,
    BootcampRegistration,
    Course,
    Hackathon,
    HackathonFeedbackAnswer,
    HackathonFeedbackForm,
    HackathonFeedbackQuestion,
    HackathonFeedbackResponse,
    HackathonRegistration,
    User,
)
from .permissions import IsLeadOrAdmin
from .serializers import (
    HackathonFeedbackFormSerializer,
    HackathonFeedbackFormUpdateSerializer,
    HackathonFeedbackSubmissionSerializer,
)

AnswerType = HackathonFeedbackQuestion.AnswerType
FEEDBACK_EMOJI_RATINGS = ["😡", "😕", "😐", "😊", "🤩"]
CHOICE_TYPES = {AnswerType.SINGLE_CHOICE, AnswerType.MULTIPLE_CHOICE, AnswerType.DROPDOWN}


def _question(text, answer_type, required=True, options=None):
    return {"text": text, "answer_type": answer_type, "is_required": required, "options": options or []}


DEFAULT_QUESTIONS = {
    "hackathons": [
        _question("How would you rate your overall hackathon experience?", AnswerType.RATING),
        _question("How well was the hackathon organized?", AnswerType.RATING),
        _question("How helpful were the mentors and coordinators?", AnswerType.RATING),
        _question("How would you rate the problem statements?", AnswerType.RATING),
        _question("What did you enjoy most about this hackathon?", AnswerType.LONG_ANSWER, False),
        _question("What challenges did you face during the hackathon?", AnswerType.LONG_ANSWER, False),
        _question("What improvements would you suggest for future hackathons?", AnswerType.LONG_ANSWER, False),
        _question("Would you participate in our future hackathons?", AnswerType.SINGLE_CHOICE, True,
                  ["Definitely", "Maybe", "No"]),
    ],
    "bootcamps": [
        _question("How would you rate this bootcamp overall?", AnswerType.RATING),
        _question("How useful was the content?", AnswerType.RATING),
        _question("How would you rate the instructor?", AnswerType.RATING),
        _question("How was the pace of the sessions?", AnswerType.SINGLE_CHOICE, True,
                  ["Too slow", "Just right", "Too fast"]),
        _question("What was the most valuable thing you learned?", AnswerType.LONG_ANSWER, False),
        _question("What should we improve next time?", AnswerType.LONG_ANSWER, False),
    ],
    "courses": [
        _question("How would you rate this course overall?", AnswerType.RATING),
        _question("How would you rate the instructor?", AnswerType.RATING),
        _question("How was the pace of the course?", AnswerType.SINGLE_CHOICE, True,
                  ["Too slow", "Just right", "Too fast"]),
        _question("Which part of the course helped you most?", AnswerType.LONG_ANSWER, False),
        _question("What should we improve?", AnswerType.LONG_ANSWER, False),
        _question("Would you recommend this course to a friend?", AnswerType.SINGLE_CHOICE, True,
                  ["Yes", "Maybe", "No"]),
    ],
}


def is_admin(user):
    return user.is_staff or user.is_superuser


# --------------------------------------------------------------------------- targets


class FeedbackTarget:
    """Rules for one kind of event. Subclasses set ``model``, ``field`` and ``noun``."""

    model = None
    field = None
    noun = "event"
    group_label = "Group"

    def manage(self, request, pk):
        event = get_object_or_404(self.model, pk=pk)
        user = request.user
        if user.role != User.Role.LEAD and not is_admin(user):
            raise PermissionDenied("Lead access is required to manage feedback.")
        self.check_manager(user, event)
        return event

    def check_manager(self, user, event):
        if not is_admin(user) and event.created_by_id != user.id:
            raise PermissionDenied("You can only manage feedback for your own {}s.".format(self.noun))

    def answer(self, request, pk):
        """Return the event if the current student may answer its form."""
        raise NotImplementedError

    def participants(self, event):
        """Yield (user, group name) for everyone the lead expects a response from."""
        raise NotImplementedError

    def default_title(self, event):
        return "{} Feedback".format(event.title)

    def form_for(self, event):
        return HackathonFeedbackForm.objects.filter(**{self.field: event}).first()


class HackathonTarget(FeedbackTarget):
    model = Hackathon
    field = "hackathon"
    noun = "hackathon"
    group_label = "Team"

    def answer(self, request, pk):
        if request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Student access is required to submit hackathon feedback.")
        hackathon = get_object_or_404(Hackathon, pk=pk, is_published=True)
        get_object_or_404(
            HackathonRegistration, hackathon=hackathon, user=request.user,
            payment_status=HackathonRegistration.PaymentStatus.CONFIRMED,
        )
        return hackathon

    def participants(self, event):
        for registration in HackathonRegistration.objects.filter(
            hackathon=event, payment_status=HackathonRegistration.PaymentStatus.CONFIRMED,
        ).select_related("user", "team"):
            yield registration.user, registration.team.name if registration.team else registration.team_name


class BootcampTarget(FeedbackTarget):
    model = Bootcamp
    field = "bootcamp"
    noun = "bootcamp"
    group_label = "Department"

    def answer(self, request, pk):
        if request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Student access is required to submit bootcamp feedback.")
        bootcamp = get_object_or_404(Bootcamp, pk=pk, is_published=True)
        if not BootcampRegistration.objects.filter(
            bootcamp=bootcamp, user=request.user, status=BootcampRegistration.Status.APPROVED,
        ).exists():
            raise PermissionDenied("Feedback is available to approved participants of this bootcamp.")
        return bootcamp

    def participants(self, event):
        for registration in BootcampRegistration.objects.filter(
            bootcamp=event, status=BootcampRegistration.Status.APPROVED,
        ).select_related("user"):
            yield registration.user, registration.department


class CourseTarget(FeedbackTarget):
    model = Course
    field = "course"
    noun = "course"
    group_label = "Branch"

    def check_manager(self, user, event):
        # Courses are managed by every lead (see course_views.require_lead).
        return None

    def answer(self, request, pk):
        if request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Student access is required to submit course feedback.")
        course = get_object_or_404(Course, pk=pk)
        check_course_access(course, request.user)
        return course

    def participants(self, event):
        for student in learner_queryset(event):
            yield student, "{} · Year {}".format(student.branch, student.year_of_study) if student.branch else ""


TARGETS = {"hackathons": HackathonTarget(), "bootcamps": BootcampTarget(), "courses": CourseTarget()}


def target_for(kind):
    target = TARGETS.get(kind)
    if target is None:
        raise Http404
    return target


# --------------------------------------------------------------------------- answers


def validate_feedback_answer(question, value):
    empty = value is None or value == "" or value == []
    if question.answer_type in (AnswerType.SHORT_ANSWER, AnswerType.LONG_ANSWER):
        if not isinstance(value, str):
            if empty:
                value = ""
            else:
                raise ValidationError({"detail": "Text answers must be strings."})
        value = value.strip()
        limit = 500 if question.answer_type == AnswerType.SHORT_ANSWER else 5000
        if len(value) > limit:
            raise ValidationError({"detail": "A text answer is too long."})
        empty = not value
    elif question.answer_type in (AnswerType.SINGLE_CHOICE, AnswerType.DROPDOWN):
        if empty:
            value = None
        elif not isinstance(value, str) or value not in question.options:
            raise ValidationError({"detail": "Choose one of the listed options."})
    elif question.answer_type == AnswerType.MULTIPLE_CHOICE:
        if empty:
            value = []
        elif (
            not isinstance(value, list)
            or any(not isinstance(option, str) or option not in question.options for option in value)
            or len(value) != len(set(value))
        ):
            raise ValidationError({"detail": "Choose valid, non-duplicate options."})
    elif question.answer_type == AnswerType.RATING:
        if empty:
            value = None
        elif isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > 5:
            raise ValidationError({"detail": "Choose a rating from 1 to 5."})
    elif question.answer_type == AnswerType.YES_NO:
        if empty:
            value = None
        elif not isinstance(value, bool):
            raise ValidationError({"detail": "Choose Yes or No."})
    elif question.answer_type == AnswerType.EMOJI_RATING:
        if empty:
            value = None
        elif not isinstance(value, str) or value not in FEEDBACK_EMOJI_RATINGS:
            raise ValidationError({"detail": "Choose one of the available emoji ratings."})

    if question.is_required and (empty or value is None):
        raise ValidationError({"detail": "Answer the required question: {}".format(question.text)})
    return value


def answer_rows(feedback_response):
    return [{
        "question_id": answer.question_id,
        "question_text": answer.question_text_snapshot,
        "answer_type": answer.answer_type_snapshot,
        "options": answer.options_snapshot,
        "value": answer.value,
    } for answer in feedback_response.answers.all()]


def answer_label(value):
    if value is None or value == "" or value == []:
        return ""
    if value is True:
        return "Yes"
    if value is False:
        return "No"
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value)


def csv_cell(value):
    text = "" if value is None else str(value)
    # Stop spreadsheet apps from treating student-entered text as a formula.
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


# --------------------------------------------------------------------------- lead views


class FeedbackManageView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def get(self, request, kind, pk):
        target = target_for(kind)
        form = target.form_for(target.manage(request, pk))
        return Response(HackathonFeedbackFormSerializer(form).data if form else None)

    def post(self, request, kind, pk):
        target = target_for(kind)
        event = target.manage(request, pk)
        with transaction.atomic():
            form, created = HackathonFeedbackForm.objects.get_or_create(
                **{target.field: event},
                defaults={"created_by": request.user, "title": target.default_title(event)[:180]},
            )
            if created:
                HackathonFeedbackQuestion.objects.bulk_create([
                    HackathonFeedbackQuestion(form=form, order=index, **question)
                    for index, question in enumerate(DEFAULT_QUESTIONS[kind])
                ])
        form.refresh_from_db()
        return Response(
            HackathonFeedbackFormSerializer(form).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def patch(self, request, kind, pk):
        target = target_for(kind)
        event = target.manage(request, pk)
        form = get_object_or_404(HackathonFeedbackForm, **{target.field: event})
        serializer = HackathonFeedbackFormUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        questions = data["questions"]
        if form.status == HackathonFeedbackForm.Status.PUBLISHED and not questions:
            raise ValidationError({"questions": "A published feedback form must have at least one question."})
        existing_questions = {question.id: question for question in form.questions.all()}
        if any("id" in item and item["id"] not in existing_questions for item in questions):
            raise ValidationError({"questions": "A question does not belong to this feedback form."})

        with transaction.atomic():
            for field in ("title", "welcome_message", "allow_resubmission"):
                if field in data:
                    setattr(form, field, data[field])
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
                else:
                    question = HackathonFeedbackQuestion.objects.create(form=form, **question_data)
                retained_ids.append(question.id)
            # Removed questions are deactivated, so earlier answers keep their question link.
            form.questions.exclude(pk__in=retained_ids).update(is_active=False)
        form.refresh_from_db()
        return Response(HackathonFeedbackFormSerializer(form).data)


class FeedbackPublishView(APIView):
    """Publish a draft form, or reopen a closed one."""

    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def post(self, request, kind, pk):
        target = target_for(kind)
        form = get_object_or_404(HackathonFeedbackForm, **{target.field: target.manage(request, pk)})
        if not form.questions.filter(is_active=True).exists():
            raise ValidationError({"detail": "Add at least one question before publishing."})
        form.status = HackathonFeedbackForm.Status.PUBLISHED
        form.published_at = timezone.now()
        form.closed_at = None
        form.save(update_fields=["status", "published_at", "closed_at", "updated_at"])
        return Response(HackathonFeedbackFormSerializer(form).data)


class FeedbackCloseView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def post(self, request, kind, pk):
        target = target_for(kind)
        form = get_object_or_404(HackathonFeedbackForm, **{target.field: target.manage(request, pk)})
        if form.status != HackathonFeedbackForm.Status.PUBLISHED:
            raise ValidationError({"detail": "Only a published feedback form can be closed."})
        form.status = HackathonFeedbackForm.Status.CLOSED
        form.closed_at = timezone.now()
        form.save(update_fields=["status", "closed_at", "updated_at"])
        return Response(HackathonFeedbackFormSerializer(form).data)


def response_table(target, event, form):
    responses = {response.student_id: response for response in form.responses.all()} if form else {}
    rows = []
    seen = set()
    for user, group in target.participants(event):
        if user.id in seen:
            continue
        seen.add(user.id)
        feedback_response = responses.get(user.id)
        rows.append({
            "student_id": user.id,
            "student_name": user.full_name or user.username,
            "roll_number": user.username,
            "team_name": group or "",
            "status": "submitted" if feedback_response else "pending",
            "response_id": feedback_response.id if feedback_response else None,
            "submitted_at": feedback_response.submitted_at.isoformat() if feedback_response else None,
            "updated_at": feedback_response.updated_at.isoformat()
            if feedback_response and feedback_response.updated_at else None,
        })
    return rows, responses


def feedback_analytics(form):
    question_groups = {}
    for answer in HackathonFeedbackAnswer.objects.filter(response__form=form).order_by("question__order", "id").iterator():
        value = answer.value
        if value is None or value == "" or value == []:
            continue
        key = (answer.question_id, answer.question_text_snapshot, answer.answer_type_snapshot,
               tuple(answer.options_snapshot or []))
        group = question_groups.setdefault(key, {
            "question": answer.question_text_snapshot, "answer_type": answer.answer_type_snapshot,
            "responses": 0, "rating_total": 0, "rating_count": 0, "distribution": {},
        })
        group["responses"] += 1
        if answer.answer_type_snapshot == AnswerType.RATING and isinstance(value, int) and not isinstance(value, bool):
            group["rating_total"] += value
            group["rating_count"] += 1
        if answer.answer_type_snapshot in {
            AnswerType.SINGLE_CHOICE, AnswerType.MULTIPLE_CHOICE, AnswerType.DROPDOWN,
            AnswerType.RATING, AnswerType.YES_NO, AnswerType.EMOJI_RATING,
        }:
            for item in value if isinstance(value, list) else [value]:
                label = answer_label(item)
                group["distribution"][label] = group["distribution"].get(label, 0) + 1
    return [{
        "question": group["question"],
        "answer_type": group["answer_type"],
        "responses": group["responses"],
        "average_rating": round(group["rating_total"] / group["rating_count"], 2) if group["rating_count"] else None,
        "distribution": [{"label": label, "count": count} for label, count in group["distribution"].items()],
    } for group in question_groups.values()]


class FeedbackResponsesView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def get(self, request, kind, pk):
        target = target_for(kind)
        event = target.manage(request, pk)
        form = target.form_for(event)
        results, responses = response_table(target, event, form)
        total_count = len(results)
        submitted_count = sum(row["status"] == "submitted" for row in results)
        groups = sorted({row["team_name"] for row in results}, key=str.casefold)

        filter_status = request.query_params.get("status", "all")
        if filter_status not in {"all", "submitted", "pending"}:
            raise ValidationError({"status": "Use all, submitted, or pending."})
        if filter_status != "all":
            results = [row for row in results if row["status"] == filter_status]
        search = request.query_params.get("search", "").strip().casefold()
        if search:
            results = [
                row for row in results
                if search in row["student_name"].casefold() or search in row["roll_number"].casefold()
                or search in row["team_name"].casefold()
            ]
        group_filter = request.query_params.get("team", "").strip().casefold()
        if group_filter:
            results = [row for row in results if row["team_name"].casefold() == group_filter]
        ordering = request.query_params.get("ordering", "-submitted_at")
        if ordering not in {"submitted_at", "-submitted_at"}:
            raise ValidationError({"ordering": "Use submitted_at or -submitted_at."})
        results.sort(key=lambda row: row["submitted_at"] or "", reverse=ordering == "-submitted_at")

        return Response({
            "form_status": form.status if form else None,
            "group_label": target.group_label,
            "total_registrations": total_count,
            "submitted_count": submitted_count,
            "pending_count": total_count - submitted_count,
            "response_rate": round(submitted_count * 100 / total_count, 1) if total_count else 0,
            "teams": groups,
            "analytics": feedback_analytics(form) if form else [],
            "results": results,
        })


class FeedbackResponseDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def get(self, request, kind, pk, response_id):
        target = target_for(kind)
        event = target.manage(request, pk)
        feedback_response = get_object_or_404(
            HackathonFeedbackResponse.objects.select_related("student", "form").prefetch_related("answers"),
            pk=response_id, **{"form__" + target.field: event},
        )
        group = next((group for user, group in target.participants(event) if user.id == feedback_response.student_id), "")
        student = feedback_response.student
        return Response({
            "id": feedback_response.id,
            "student_id": student.id,
            "student_name": student.full_name or student.username,
            "roll_number": student.username,
            "team_name": group or "",
            "group_label": target.group_label,
            "submitted_at": feedback_response.submitted_at.isoformat(),
            "updated_at": feedback_response.updated_at.isoformat() if feedback_response.updated_at else None,
            "answers": answer_rows(feedback_response),
        })


class FeedbackExportView(APIView):
    """CSV of every submitted response, one column per question."""

    permission_classes = [permissions.IsAuthenticated, IsLeadOrAdmin]

    def get(self, request, kind, pk):
        target = target_for(kind)
        event = target.manage(request, pk)
        form = get_object_or_404(HackathonFeedbackForm, **{target.field: event})
        groups = {user.id: group for user, group in target.participants(event)}
        responses = list(
            form.responses.select_related("student").prefetch_related("answers").order_by("submitted_at", "id")
        )
        # Columns follow the current question order; answers to removed questions follow.
        columns = [(question.id, question.text) for question in form.questions.order_by("order", "id")]
        known = {question_id for question_id, _ in columns}
        for feedback_response in responses:
            for answer in feedback_response.answers.all():
                if answer.question_id not in known:
                    known.add(answer.question_id)
                    columns.append((answer.question_id, answer.question_text_snapshot))

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="feedback-{}-{}.csv"'.format(kind, event.pk)
        writer = csv.writer(response)
        writer.writerow(["Student", "Username", target.group_label, "Submitted at", "Edited at"]
                        + [text for _, text in columns])
        for feedback_response in responses:
            values = {answer.question_id: answer.value for answer in feedback_response.answers.all()}
            student = feedback_response.student
            writer.writerow([csv_cell(value) for value in [
                student.full_name or student.username, student.username, groups.get(student.id, ""),
                timezone.localtime(feedback_response.submitted_at).isoformat(),
                timezone.localtime(feedback_response.updated_at).isoformat() if feedback_response.updated_at else "",
            ] + [answer_label(values.get(question_id)) for question_id, _ in columns]])
        return response


# --------------------------------------------------------------------------- student view


class StudentFeedbackView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, kind, pk):
        target = target_for(kind)
        event = target.answer(request, pk)
        form = target.form_for(event)
        if not form:
            return Response({"available": False, "status": "unavailable"})
        summary = {
            "title": form.title,
            "welcome_message": form.welcome_message,
            "status": form.status,
            "allow_resubmission": form.allow_resubmission,
        }
        if form.status == HackathonFeedbackForm.Status.DRAFT:
            return Response({"available": False, "status": "draft"})
        existing = form.responses.filter(student=request.user).prefetch_related("answers").first()
        body = dict(summary, available=form.status == HackathonFeedbackForm.Status.PUBLISHED,
                    submitted=bool(existing))
        if existing:
            body.update(
                submitted_at=existing.submitted_at.isoformat(),
                updated_at=existing.updated_at.isoformat() if existing.updated_at else None,
                answers=answer_rows(existing),
            )
        can_answer = form.status == HackathonFeedbackForm.Status.PUBLISHED and (
            not existing or form.allow_resubmission
        )
        body["can_submit"] = can_answer
        if can_answer:
            body["form"] = HackathonFeedbackFormSerializer(form).data
        return Response(body)

    def post(self, request, kind, pk):
        target = target_for(kind)
        event = target.answer(request, pk)
        form = get_object_or_404(HackathonFeedbackForm, **{target.field: event})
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
        cleaned_answers = [(question, validate_feedback_answer(question, values.get(question.id))) for question in questions]

        def build_answers(feedback_response):
            HackathonFeedbackAnswer.objects.bulk_create([
                HackathonFeedbackAnswer(
                    response=feedback_response, question=question,
                    question_text_snapshot=question.text, answer_type_snapshot=question.answer_type,
                    options_snapshot=question.options, value=value,
                )
                for question, value in cleaned_answers
            ])

        resubmitted = False
        try:
            with transaction.atomic():
                locked_form = HackathonFeedbackForm.objects.select_for_update().get(pk=form.pk)
                if locked_form.status != HackathonFeedbackForm.Status.PUBLISHED:
                    raise ValidationError({"detail": "This feedback form is not accepting responses."})
                feedback_response = (
                    HackathonFeedbackResponse.objects.select_for_update()
                    .filter(form=locked_form, student=request.user).first()
                )
                if feedback_response is None:
                    feedback_response = HackathonFeedbackResponse.objects.create(form=locked_form, student=request.user)
                elif locked_form.allow_resubmission:
                    # The student's own previous answers are replaced by the new submission.
                    feedback_response.answers.all().delete()
                    feedback_response.updated_at = timezone.now()
                    feedback_response.save(update_fields=["updated_at"])
                    resubmitted = True
                else:
                    raise ValidationError({"detail": "You have already submitted feedback for this {}.".format(target.noun)})
                build_answers(feedback_response)
        except IntegrityError:
            raise ValidationError({"detail": "You have already submitted feedback for this {}.".format(target.noun)})
        return Response(
            {
                "detail": "Your feedback has been updated." if resubmitted else "Feedback submitted successfully.",
                "submitted_at": feedback_response.submitted_at.isoformat(),
                "updated_at": feedback_response.updated_at.isoformat() if feedback_response.updated_at else None,
            },
            status=status.HTTP_200_OK if resubmitted else status.HTTP_201_CREATED,
        )
