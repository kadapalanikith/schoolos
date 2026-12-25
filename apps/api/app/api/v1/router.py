from fastapi import APIRouter

from app.api.v1 import (
    academic_settings,
    academics,
    analytics,
    announcements,
    assignments,
    attachments,
    attendance,
    auth,
    communication,
    config,
    conversations,
    dashboard,
    exams,
    fees_billing,
    fees_family,
    fees_reports,
    fees_setup,
    health,
    intelligence,
    leave,
    marks,
    notifications,
    payment_webhooks,
    people,
    platform,
    privacy,
    public,
    report_cards,
    reports,
    school,
    students,
    timetable,
)
from app.core.config import get_settings

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(public.router)
api_router.include_router(auth.router)
api_router.include_router(platform.router)
api_router.include_router(school.router)
api_router.include_router(school.me_router)
for module in (
    config,
    academic_settings,
    academics,
    analytics,
    assignments,
    students,
    people,
    timetable,
    attendance,
    leave,
    exams,
    marks,
    notifications,
    dashboard,
    report_cards,
    reports,
    fees_setup,
    fees_billing,
    fees_reports,
    fees_family,
    payment_webhooks,
    announcements,
    attachments,
    conversations,
    communication,
    intelligence,
    privacy,
):
    api_router.include_router(module.router)
    if hasattr(module, "me_router"):
        api_router.include_router(module.me_router)
api_router.include_router(communication.webhooks)

if get_settings().dev_tools_enabled:
    from app.api.v1 import dev

    api_router.include_router(dev.router)
