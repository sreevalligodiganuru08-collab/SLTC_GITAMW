"""Signature blocks chosen under "Customize certificate".

Hackathon, bootcamp and course certificate generation all accept the same
``signatories`` list, so the three portals offer the same options:

    [{"role": "hod", "name": "Dr. A. Rao", "department": "CSE",
      "signature_data": "data:image/png;base64,..."}, ...]

``signature_data`` comes from the lead's upload through
``/api/certificate-signature-preview/`` (PNG, or a PDF's first page converted to
PNG) and is optional: an empty signature line is printed when it is missing.
"""
import base64

from django.core.files.base import ContentFile
from rest_framework.exceptions import ValidationError

from .models import CertificateSignatory

Role = CertificateSignatory.Role
MAX_SIGNATORIES = 5
# Course certificates may also be signed by the course instructor.
EVENT_ROLES = (Role.COMMUNITY_LEAD, Role.COMMUNITY_MEMBER, Role.HOD, Role.FACULTY_COORDINATOR, Role.PRINCIPAL)
COURSE_ROLES = EVENT_ROLES + (Role.COURSE_INSTRUCTOR,)


def designation_for(role, department=""):
    if role == Role.HOD:
        return "Head of the Department, {}".format(department) if department else Role.HOD.label
    return Role(role).label


def parse_signatories(raw, allowed_roles=EVENT_ROLES):
    """Validate the request's ``signatories``. Returns None when it was not sent."""
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw:
        raise ValidationError({"signatories": "Choose at least one signature for the certificate."})
    if len(raw) > MAX_SIGNATORIES:
        raise ValidationError({"signatories": "A certificate can carry at most {} signatures.".format(MAX_SIGNATORIES)})
    from .views import signature_data_content

    allowed = {str(role) for role in allowed_roles}
    parsed = []
    seen = set()
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise ValidationError({"signatories": "Each signature must be an object."})
        role = str(entry.get("role") or "")
        if role not in allowed:
            raise ValidationError({"signatories": "Unknown signature type: {}.".format(role or "blank")})
        if role in seen:
            raise ValidationError({"signatories": "{} is selected twice.".format(Role(role).label)})
        seen.add(role)
        name = str(entry.get("name") or "").strip()
        department = str(entry.get("department") or "").strip()
        if len(name) > 160:
            raise ValidationError({"signatories": "{} name must be 160 characters or fewer.".format(Role(role).label)})
        if len(department) > 120:
            raise ValidationError({"signatories": "Department name must be 120 characters or fewer."})
        if role == Role.HOD and not department:
            raise ValidationError({"signatories": "Enter the department name for the HOD signature."})
        if role != Role.HOD:
            department = ""
        parsed.append({
            "role": role,
            "name": name,
            "department": department,
            "designation": designation_for(role, department),
            "signature": signature_data_content(entry.get("signature_data"), "signatories"),
            "position": index,
        })
    return parsed


def legacy_fields(parsed):
    """Fill the original two signatory text fields from the first two signatures."""
    first = parsed[0]
    second = parsed[1] if len(parsed) > 1 else None
    return {
        "signatory_name": first["name"] or Role(first["role"]).label,
        "signatory_designation": first["designation"],
        "second_signatory_name": (second["name"] or Role(second["role"]).label) if second else "",
        "second_signatory_designation": second["designation"] if second else "",
    }


def attach_signatories(certificate, parsed):
    for entry in parsed:
        signatory = CertificateSignatory(
            certificate=certificate, role=entry["role"], name=entry["name"],
            designation=entry["designation"], department=entry["department"], position=entry["position"],
        )
        if entry["signature"]:
            signatory.signature.save("{}.png".format(entry["role"].replace("_", "-")), ContentFile(entry["signature"]), save=False)
        signatory.save()


def signature_data_url(field):
    if not field:
        return ""
    try:
        field.open("rb")
        return "data:image/png;base64,{}".format(base64.b64encode(field.read()).decode("ascii"))
    except (FileNotFoundError, OSError, ValueError):
        return ""
    finally:
        try:
            field.close()
        except (OSError, ValueError):
            pass


def signatories_payload(certificate):
    return [
        {
            "role": signatory.role,
            "name": signatory.name,
            "designation": signatory.designation,
            "department": signatory.department,
            "signature_data": signature_data_url(signatory.signature),
        }
        for signatory in certificate.signatories.all()
    ]


def pdf_signatories(certificate):
    """Signature blocks for the PDF, or None for the original two-signature layout."""
    manager = getattr(certificate, "signatories", None)
    if manager is None or not hasattr(manager, "all"):
        return None
    rows = list(manager.all())
    return rows or None
