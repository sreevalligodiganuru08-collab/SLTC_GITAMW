from rest_framework.permissions import BasePermission


class IsLead(BasePermission):
    message = "Lead access is required for this action."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role == "lead"
        )


class IsLeadOrAdmin(BasePermission):
    message = "Authorized Lead or administrator access is required for this action."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (user.role == "lead" or user.is_staff or user.is_superuser)
        )


class IsStudent(BasePermission):
    message = "Student access is required for this action."

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.role == "student"
        )
