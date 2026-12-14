"""Central RBAC registry — the authority for every backend permission check.

Kept identical to packages/types/src/roles.ts (verified by tests/test_rbac.py) so
clients can derive navigation from the permissions the server grants. Default deny:
a permission not listed for a role is refused.
"""

from enum import StrEnum


class Role(StrEnum):
    PLATFORM_SUPER_ADMIN = "platform_super_admin"
    SCHOOL_ADMIN = "school_admin"
    TEACHER = "teacher"
    STUDENT = "student"
    PARENT = "parent"


PLATFORM_ROLES = frozenset({Role.PLATFORM_SUPER_ADMIN})
SCHOOL_ROLES = frozenset({Role.SCHOOL_ADMIN, Role.TEACHER, Role.STUDENT, Role.PARENT})
# Roles that must use TOTP multi-factor authentication.
MFA_REQUIRED_ROLES = frozenset({Role.PLATFORM_SUPER_ADMIN, Role.SCHOOL_ADMIN})
# Roles that sign in with a password (parents use phone OTP).
PASSWORD_ROLES = frozenset(
    {Role.PLATFORM_SUPER_ADMIN, Role.SCHOOL_ADMIN, Role.TEACHER, Role.STUDENT}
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
    "students.read.linked_children",
    "exams.manage",
    "marks.enter",
    "marks.publish",
    "marks.read.self",
    "marks.read.linked_children",
    "fees.manage",
    "fees.read.linked_children",
    "notices.publish",
    "notices.read",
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
            "attendance.mark",
            "attendance.read.school",
            "attendance.qr.issue",
            "exams.manage",
            "marks.publish",
            "fees.manage",
            "notices.publish",
            "notices.read",
        }
    ),
    Role.TEACHER: frozenset(
        {
            "attendance.mark",
            "attendance.read.assigned_classes",
            "attendance.qr.issue",
            "marks.enter",
            "notices.publish",
            "notices.read",
        }
    ),
    Role.STUDENT: frozenset({"attendance.read.self", "marks.read.self", "notices.read"}),
    Role.PARENT: frozenset(
        {
            "students.read.linked_children",
            "attendance.read.linked_children",
            "marks.read.linked_children",
            "fees.read.linked_children",
            "notices.read",
        }
    ),
}

# Which roles a holder of a permission may grant through invitations / role assignment.
# School admins can never grant platform roles (they are not in this table at all).
INVITABLE_ROLES_BY_PERMISSION: dict[str, frozenset[Role]] = {
    "school.staff.manage": frozenset({Role.SCHOOL_ADMIN, Role.TEACHER}),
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
