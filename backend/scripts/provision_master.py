"""One-time, local-operator-only bootstrap of initial SUPER_ADMIN.

Run interactively INSIDE backend container from your PC shell. Never embed a
master password in the repository or command line history.
"""
import argparse
from getpass import getpass
from sqlalchemy import select

from app.core.security import hash_password
from app.core.audit import record_audit_event
from app.db.session import SessionLocal
from app.models.identity import Role, User


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True, help="Verified master email for new account")
    args = parser.parse_args()
    email = args.email.strip().lower()
    if not email or "@" not in email:
        parser.error("Valid master email required")
    password = getpass("Choose new TravelHub master password (12+ chars): ")
    again = getpass("Confirm new master password: ")
    if len(password) < 12 or len(password.encode("utf-8")) > 72 or password != again:
        raise SystemExit("Password mismatch or invalid length (12+ characters, max 72 bytes)")
    with SessionLocal() as db:
        existing_master = db.scalar(
            select(User).join(User.roles).where(Role.code == "SUPER_ADMIN").limit(1)
        )
        if existing_master is not None:
            raise SystemExit("A SUPER_ADMIN already exists. Refusing to bootstrap another.")
        existing_email = db.scalar(select(User).where(User.email == email))
        if existing_email is not None:
            raise SystemExit("Email already exists. Refusing automatic role elevation.")
        role = db.scalar(select(Role).where(Role.code == "SUPER_ADMIN"))
        if role is None:
            role = Role(code="SUPER_ADMIN", description="Full system administration")
            db.add(role)
        user = User(email=email, password_hash=hash_password(password), is_active=True,
                    display_name="Master administrator", roles=[role])
        db.add(user)
        db.flush()
        record_audit_event(db, actor_user_id=None, action="master.bootstrap",
                           resource_type="user", resource_id=user.id, details={"local_only": True})
        db.commit()
    print("Initial SUPER_ADMIN provisioned. Use its password at TravelHub Admin login.")


if __name__ == "__main__":
    main()
