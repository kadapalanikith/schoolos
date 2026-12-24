"""Central RBAC registry — the authority for every backend permission check.

Kept identical to packages/types/src/roles.ts (verified by tests/test_rbac.py) so
clients can derive navigation from the permissions the server grants. Default deny:
a permission not listed for a role is refused.
"""

from enum import StrEnum


class Role(StrEnum):
    PLATFORM_SUPER_ADMIN = "platform_super_admin"
    SCHOOL_ADMIN = "school_admin"
    ACCOUNTANT = "accountant"
    TEACHER = "teacher"
    STUDENT = "student"
    PARENT = "parent"


PLATFORM_ROLES = frozenset({Role.PLATFORM_SUPER_ADMIN})
SCHOOL_ROLES = frozenset(
    {Role.SCHOOL_ADMIN, Role.ACCOUNTANT, Role.TEACHER, Role.STUDENT, Role.PARENT}
)
# Roles that must use TOTP multi-factor authentication.
MFA_REQUIRED_ROLES = frozenset({Role.PLATFORM_SUPER_ADMIN, Role.SCHOOL_ADMIN, Role.ACCOUNTANT})
# Roles that sign in with a password (parents use phone OTP).
PASSWORD_ROLES = frozenset(
    {Role.PLATFORM_SUPER_ADMIN, Role.SCHOOL_ADMIN, Role.ACCOUNTANT, Role.TEACHER, Role.STUDENT}
)

PERMISSIONS: tuple[str, ...] = (
    "platform.schools.review",
    "platform.schools.manage",
    "platform.audit.read",
    "school.settings.manage",
    "school.academic_structure.manage",
    "school.staff.manage",
    "school.students.manage",
    "school.guardians.manage",
    "school.audit.read",
    "attendance.mark",
    "attendance.read.school",
    "attendance.read.assigned_classes",
    "attendance.read.self",
    "attendance.read.linked_children",
    "attendance.qr.issue",
    "attendance.qr.check_in",
    "students.read.assigned_classes",
    "students.read.linked_children",
    "school.timetable.manage",
    "timetable.read.own",
    "timetable.read.linked_children",
    "calendar.read",
    "leave.request.self",
    "leave.request.linked_children",
    "leave.approve",
    "leave.approve.assigned_classes",
    "school.reports.read",
    "assignments.manage.assigned",
    "assignments.read.school",
    "assignments.submit",
    "assignments.read.linked_children",
    "exams.manage",
    "marks.enter",
    "marks.publish",
    "marks.read.self",
    "marks.read.linked_children",
    "fees.manage",
    "fees.record_payments",
    "fees.approve",
    "fees.reports.read",
    "fees.gateway.manage",
    "fees.read.self",
    "fees.read.linked_children",
    "fees.pay.linked_children",
    "notices.publish",
    "notices.manage",
    "notices.read",
    "messages.oversee",
    "messages.assigned_classes",
    "messages.linked_children",
    "communication.manage",
)

ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.PLATFORM_SUPER_ADMIN: frozenset(
        {"platform.schools.review", "platform.schools.manage", "platform.audit.read"}
    ),
    Role.SCHOOL_ADMIN: frozenset(
        {
            "school.settings.manage",
            "school.academic_structure.manage",
            "school.staff.manage",
            "school.students.manage",
            "school.guardians.manage",
            "school.audit.read",
            "school.timetable.manage",
            "school.reports.read",
            "attendance.mark",
            "attendance.read.school",
            "attendance.qr.issue",
            "calendar.read",
            "leave.approve",
            "assignments.read.school",
            "exams.manage",
            "marks.publish",
            "fees.manage",
            "fees.record_payments",
            "fees.approve",
            "fees.reports.read",
            "fees.gateway.manage",
            "notices.publish",
            "notices.manage",
            "notices.read",
            "messages.oversee",
            "communication.manage",
        }
    ),
    # Prepares and records; approving concessions, credits and refunds stays with the admin.
    Role.ACCOUNTANT: frozenset(
        {
            "fees.manage",
            "fees.record_payments",
            "fees.reports.read",
            "calendar.read",
            "notices.read",
        }
    ),
    Role.TEACHER: frozenset(
        {
            "attendance.mark",
            "attendance.read.assigned_classes",
            "attendance.qr.issue",
            "students.read.assigned_classes",
            "timetable.read.own",
            "calendar.read",
            "leave.request.self",
            "leave.approve.assigned_classes",
            "assignments.manage.assigned",
            "marks.enter",
            "notices.publish",
            "notices.read",
            "messages.assigned_classes",
        }
    ),
    Role.STUDENT: frozenset(
        {
            "attendance.read.self",
            "attendance.qr.check_in",
            "timetable.read.own",
            "calendar.read",
            "assignments.submit",
            "marks.read.self",
            "fees.read.self",
            "notices.read",
        }
    ),
    Role.PARENT: frozenset(
        {
            "students.read.linked_children",
            "attendance.read.linked_children",
            "timetable.read.linked_children",
            "calendar.read",
            "leave.request.linked_children",
            "assignments.read.linked_children",
            "marks.read.linked_children",
            "fees.read.linked_children",
            "fees.pay.linked_children",
            "notices.read",
            "messages.linked_children",
        }
    ),
}

# Which roles a holder of a permission may grant through invitations / role assignment.
# School admins can never grant platform roles (they are not in this table at all).
INVITABLE_ROLES_BY_PERMISSION: dict[str, frozenset[Role]] = {
    "school.staff.manage": frozenset({Role.SCHOOL_ADMIN, Role.ACCOUNTANT, Role.TEACHER}),
    "school.students.manage": frozenset({Role.STUDENT}),
    "school.guardians.manage": frozenset({Role.PARENT}),
}


def permissions_for(role: Role) -> frozenset[str]:
    return ROLE_PERMISSIONS.get(role, frozenset())


def can_grant(granter_permissions: frozenset[str], role: Role) -> bool:
    return any(
        role in roles
        for perm, roles in INVITABLE_ROLES_BY_PERMISSION.items()
        if perm in granter_permissions
    )
