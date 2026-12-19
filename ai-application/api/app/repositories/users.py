"""Database queries for users. Routers never write SQL themselves; they call these functions."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User


async def create(db: AsyncSession, *, email: str, full_name: str, password_hash: str,
                 role: str) -> User:
    user = User(email=email.lower(), full_name=full_name.strip(), password_hash=password_hash,
                role=role)
    db.add(user)
    await db.flush()   # sends the INSERT now: a duplicate email fails here
    return user


async def get_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(select(User).where(User.email == email.lower()))
    return result.scalar_one_or_none()
