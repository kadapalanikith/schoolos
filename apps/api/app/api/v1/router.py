from fastapi import APIRouter

from app.api.v1 import (
    academic_settings,
    academics,
    analytics,
    assignments,
    attendance,
    auth,
    config,
    dashboard,
    exams,
    health,
    leave,
    marks,
    notifications,
    people,
    platform,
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
):
    api_router.include_router(module.router)
    if hasattr(module, "me_router"):
        api_router.include_router(module.me_router)

if get_settings().dev_tools_enabled:
    from app.api.v1 import dev

    api_router.include_router(dev.router)
