from slowapi import Limiter
from slowapi.util import get_remote_address

from backend.config import get_settings

# In-memory storage: correct for a single process only (documented limitation).
limiter = Limiter(key_func=get_remote_address, enabled=get_settings().rate_limit_enabled)
