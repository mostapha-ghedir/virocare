"""Single import point for route dependencies."""
from backend.database import get_db
from backend.security.permissions import (get_current_user, require_active_user, require_approved_user,
                                          require_main_lab_account, require_role)

__all__ = ["get_db", "get_current_user", "require_active_user", "require_approved_user",
           "require_main_lab_account", "require_role"]
