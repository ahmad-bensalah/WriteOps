"""Create the demo users (one per role). Safe to run many times: existing users are skipped.

Run:  make seed-users
The password for all demo users comes from DEMO_USER_PASSWORD in .env (dev only).
"""

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from app.config import PROJECT_ROOT
from app.db import SessionLocal, engine
from app.models import User
from app.repositories import users as users_repo
from app.security import hash_password

DEMO_USERS = [
    ("sara@writeops.dev", "Sara Ben Ali", "journalist"),
    ("karim@writeops.dev", "Karim Haddad", "editor"),
    ("admin@writeops.dev", "Admin", "admin"),
    ("lina@writeops.dev", "Lina Trabelsi", "prompt_reviewer"),
    ("ali@writeops.dev", "Ali Mansour", "journalist"),  # 2nd journalist: ownership tests
]


def _demo_password() -> str:
    from dotenv import dotenv_values

    value = os.environ.get("DEMO_USER_PASSWORD") or \
        dotenv_values(PROJECT_ROOT / ".env").get("DEMO_USER_PASSWORD")
    if not value:
        sys.exit("Set DEMO_USER_PASSWORD in .env first.")
    return value


async def main() -> None:
    password_hash = hash_password(_demo_password())
    async with SessionLocal() as db:
        for email, name, role in DEMO_USERS:
            if await users_repo.get_by_email(db, email):
                print(f"exists   {role:16} {email}")
                continue
            db.add(User(email=email, full_name=name, role=role, password_hash=password_hash))
            print(f"created  {role:16} {email}")
        await db.commit()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
