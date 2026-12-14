from functools import lru_cache

from app.core.config import get_settings
from app.integrations.sms.base import SmsProvider
from app.integrations.sms.development import DevelopmentSmsProvider
from app.integrations.sms.guard import GuardedSmsProvider
from app.integrations.sms.msg91 import Msg91SmsProvider


@lru_cache
def get_sms_provider() -> SmsProvider:
    """The configured provider, always behind the spend/destination guard."""
    settings = get_settings()
    inner: SmsProvider = (
        Msg91SmsProvider(settings) if settings.sms_provider == "msg91" else DevelopmentSmsProvider()
    )
    return GuardedSmsProvider(inner)
