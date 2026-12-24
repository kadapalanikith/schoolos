"""Which payment accounts may be used where.

- Test accounts and the simulator: anywhere except production. Otherwise a family could clear
  real dues with test money.
- Live accounts: only in production, and only after SCHOOLOS_PAYMENTS_LIVE_ENABLED is set.
"""

from app.core.config import Settings, get_settings
from app.integrations.payments.base import Credentials, PaymentProvider
from app.integrations.payments.razorpay import RazorpayProvider
from app.integrations.payments.simulator import SimulatorProvider


def mode_of(provider: str, key_id: str) -> str | None:
    """Test or live, from the key itself. None: not a key of this provider."""
    if provider == "simulator":
        return "test"
    for prefix, mode in (("rzp_test_", "test"), ("rzp_live_", "live")):
        if key_id.startswith(prefix):
            return mode
    return None


def allowed(provider: str, mode: str, settings: Settings | None = None) -> bool:
    s = settings or get_settings()
    if provider == "simulator":
        return s.dev_tools_enabled
    if mode == "live":
        return s.is_production and s.payments_live_enabled
    return not s.is_production


def build(provider: str, credentials: Credentials) -> PaymentProvider:
    if provider == "simulator":
        return SimulatorProvider(credentials)
    return RazorpayProvider(credentials, get_settings().razorpay_base_url)
