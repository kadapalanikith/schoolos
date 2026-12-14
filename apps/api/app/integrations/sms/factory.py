from functools import lru_cache

from app.core.config import get_settings
from app.integrations.sms.base import SmsProvider
from app.integrations.sms.development import DevelopmentSmsProvider
from app.integrations.sms.msg91 import Msg91SmsProvider


@lru_cache
def get_sms_provider() -> SmsProvider:
    settings = get_settings()
    if settings.sms_provider == "msg91":
        return Msg91SmsProvider(settings)
    return DevelopmentSmsProvider()
