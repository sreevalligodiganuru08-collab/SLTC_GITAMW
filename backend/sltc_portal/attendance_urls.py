from django.urls import path

from .attendance_views import (
    AttendanceBootcampListView,
    AttendanceCredentialView,
    AttendanceExportView,
    AttendanceManualView,
    AttendancePassView,
    AttendanceRecordListView,
    AttendanceScanView,
    AttendanceSessionDetailView,
    AttendanceSessionListView,
)

urlpatterns = [
    path("bootcamp-attendance/bootcamps/", AttendanceBootcampListView.as_view(), name="bootcamp-attendance-bootcamps"),
    path("bootcamps/<int:pk>/attendance-sessions/", AttendanceSessionListView.as_view(), name="bootcamp-attendance-sessions"),
    path("bootcamp-attendance-sessions/<int:pk>/", AttendanceSessionDetailView.as_view(), name="bootcamp-attendance-session"),
    path("bootcamp-attendance-sessions/<int:pk>/scan/", AttendanceScanView.as_view(), name="bootcamp-attendance-scan"),
    path("bootcamp-attendance-sessions/<int:pk>/manual/", AttendanceManualView.as_view(), name="bootcamp-attendance-manual"),
    path("bootcamp-attendance-sessions/<int:pk>/records/", AttendanceRecordListView.as_view(), name="bootcamp-attendance-records"),
    path("bootcamp-attendance-sessions/<int:pk>/export/", AttendanceExportView.as_view(), name="bootcamp-attendance-export"),
    path("bootcamp-registrations/<int:pk>/attendance-credential/", AttendanceCredentialView.as_view(), name="bootcamp-attendance-credential"),
    path("bootcamp-registrations/<int:pk>/attendance-pass/", AttendancePassView.as_view(), name="bootcamp-attendance-pass"),
]
