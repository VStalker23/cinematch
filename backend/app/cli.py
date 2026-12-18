"""Developer commands. Usage (from backend/):

    python -m app.cli create-admin --email you@example.com
    python -m app.cli archive-fictional-seeds [--apply]
"""

import argparse
import getpass
import os
import sys

from pydantic import TypeAdapter, ValidationError
from pydantic import EmailStr
from sqlalchemy import select

from app.db import session_factory
from app.models import User
from app.security import hash_password


def create_admin(email: str) -> int:
    try:
        email = TypeAdapter(EmailStr).validate_python(email).lower()
    except ValidationError as exc:
        print(f"Invalid email: {exc.errors()[0]['msg']}")
        return 1
    password = os.environ.get("CINEMATCH_ADMIN_PASSWORD") or getpass.getpass("Admin password (hidden): ")
    if len(password) < 12:
        print("Password must be at least 12 characters.")
        return 1
    with session_factory()() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user:
            user.is_admin = True
            user.password_hash = hash_password(password)
            action = "Promoted existing user to administrator"
        else:
            db.add(User(email=email, display_name="Administrator", password_hash=hash_password(password), is_admin=True))
            action = "Created administrator"
        db.commit()
    print(f"{action}: {email}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin", help="Create or promote an administrator")
    admin.add_argument("--email", required=True)
    archive = sub.add_parser("archive-fictional-seeds", help="Review or archive unchanged legacy fictional seed entries")
    archive.add_argument("--apply", action="store_true", help="Archive eligible records; default is dry-run")
    args = parser.parse_args()
    if args.command == "create-admin":
        return create_admin(args.email)
    from app.maintenance import archive_fictional_seeds

    archive_fictional_seeds(apply=args.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
