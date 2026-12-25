from django.urls import path

from .attendance_views import (
    AttendanceBootcampListView,
    AttendanceExportView,
    AttendanceManualView,
    AttendanceQuizView,
    AttendanceRecordListView,
    AttendanceScanView,
    AttendanceSessionCodeView,
    AttendanceSessionDetailView,
    AttendanceSessionListView,
    BootcampAttendanceDashboardView,
    BootcampAttendanceExportView,
    BootcampAttendanceLogView,
    BootcampCertificateEligibilityView,
    StudentAttendanceJoinView,
    StudentAttendanceSessionsView,
    StudentAttendanceStatusView,
    StudentQuizStartView,
    StudentQuizSubmitView,
    StudentVerifyPassView,
)

urlpatterns = [
    # Lead
    path("bootcamp-attendance/bootcamps/", AttendanceBootcampListView.as_view(), name="bootcamp-attendance-bootcamps"),
    path("bootcamps/<int:pk>/attendance-sessions/", AttendanceSessionListView.as_view(), name="bootcamp-attendance-sessions"),
    path("bootcamps/<int:pk>/attendance-dashboard/", BootcampAttendanceDashboardView.as_view(), name="bootcamp-attendance-dashboard"),
    path("bootcamps/<int:pk>/attendance-export/", BootcampAttendanceExportView.as_view(), name="bootcamp-attendance-bootcamp-export"),
    path("bootcamps/<int:pk>/attendance-log/", BootcampAttendanceLogView.as_view(), name="bootcamp-attendance-log"),
    path("bootcamps/<int:pk>/certificate-eligibility/", BootcampCertificateEligibilityView.as_view(), name="bootcamp-certificate-eligibility"),
    path("bootcamp-attendance-sessions/<int:pk>/", AttendanceSessionDetailView.as_view(), name="bootcamp-attendance-session"),
    path("bootcamp-attendance-sessions/<int:pk>/new-code/", AttendanceSessionCodeView.as_view(), name="bootcamp-attendance-new-code"),
    path("bootcamp-attendance-sessions/<int:pk>/quiz/", AttendanceQuizView.as_view(), name="bootcamp-attendance-quiz"),
    path("bootcamp-attendance-sessions/<int:pk>/scan/", AttendanceScanView.as_view(), name="bootcamp-attendance-scan"),
    path("bootcamp-attendance-sessions/<int:pk>/manual/", AttendanceManualView.as_view(), name="bootcamp-attendance-manual"),
    path("bootcamp-attendance-sessions/<int:pk>/records/", AttendanceRecordListView.as_view(), name="bootcamp-attendance-records"),
    path("bootcamp-attendance-sessions/<int:pk>/export/", AttendanceExportView.as_view(), name="bootcamp-attendance-export"),
    # Student
    path("bootcamp-attendance/join/", StudentAttendanceJoinView.as_view(), name="bootcamp-attendance-join"),
    path("bootcamp-attendance/my-sessions/", StudentAttendanceSessionsView.as_view(), name="bootcamp-attendance-my-sessions"),
    path("bootcamp-attendance-sessions/<int:pk>/me/", StudentAttendanceStatusView.as_view(), name="bootcamp-attendance-me"),
    path("bootcamp-attendance-sessions/<int:pk>/quiz/start/", StudentQuizStartView.as_view(), name="bootcamp-attendance-quiz-start"),
    path("bootcamp-attendance-sessions/<int:pk>/quiz/submit/", StudentQuizSubmitView.as_view(), name="bootcamp-attendance-quiz-submit"),
    path("bootcamp-attendance-sessions/<int:pk>/verify-my-pass/", StudentVerifyPassView.as_view(), name="bootcamp-attendance-verify-own"),
]
