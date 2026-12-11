"""Create the initial administrator (the only way to create an admin; no public endpoint).
Usage: python -m scripts.create_admin            (prompts for the password, never echoed)"""
import argparse
import getpass
import sys

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.database import SessionLocal
from backend.models import User
from backend.models.enums import Role
from backend.security.password import hash_password
from backend.utils.validators import validate_password_strength, validate_username


def create_admin(db: Session, username: str, email: str, password: str) -> User:
    username, email = validate_username(username).lower(), email.strip().lower()
    validate_password_strength(password)
    if db.scalar(select(User.id).where(or_(User.username == username, User.email == email))):
        raise ValueError("username or email already exists")
    user = User(username=username, email=email, hashed_password=hash_password(password),
                role=Role.admin.value, is_active=True, is_approved=True)
    db.add(user)
    db.commit()
    return user


def main() -> int:
    parser = argparse.ArgumentParser(description="Create the initial VIROCARE administrator")
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Confirm password: "):
        print("Passwords do not match.", file=sys.stderr)
        return 1
    try:
        with SessionLocal() as db:
            user = create_admin(db, args.username, args.email, password)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Administrator '{user.username}' created.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
