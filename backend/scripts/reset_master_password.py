"""PC-operator-only emergency reset of an EXISTING SUPER_ADMIN password.

Run with an interactive terminal inside Docker; does not assign roles or create users.
"""
import argparse
from getpass import getpass
from sqlalchemy import select

from app.core.audit import record_audit_event
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.identity import User
from app.services.account_security_service import revoke_all_sessions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--email", required=True, help="Existing TravelHub SUPER_ADMIN email")
    args = parser.parse_args()
    email = args.email.strip().lower()
    password = getpass("New master password (12+ chars): ")
    confirm = getpass("Confirm new master password: ")
    if len(password) < 12 or len(password.encode("utf-8")) > 72 or password != confirm:
        raise SystemExit("Password mismatch or invalid length")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email).with_for_update())
        if user is None or not user.is_active or not any(role.code == "SUPER_ADMIN" for role in user.roles):
            raise SystemExit("Existing active SUPER_ADMIN not found; no changes made")
        user.password_hash = hash_password(password)
        revoke_all_sessions(db, user)
        record_audit_event(
            db, actor_user_id=None, action="master.password_reset_offline",
            resource_type="user", resource_id=user.id, details={"local_only": True}
        )
        db.commit()
    print("Master password updated, all prior tokens invalidated.")


if __name__ == "__main__":
    main()
