import re

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")


def validate_password_strength(password: str) -> str:
    if len(password) < 10:
        raise ValueError("password_too_short")
    if len(password) > 72:  # bcrypt input limit
        raise ValueError("password_too_long")
    if not (re.search(r"[a-z]", password) and re.search(r"[A-Z]", password) and re.search(r"\d", password)):
        raise ValueError("password_needs_upper_lower_digit")
    return password


def validate_username(username: str) -> str:
    if not USERNAME_RE.match(username):
        raise ValueError("username_invalid")
    return username
