"""Auth endpoints (handbook §10, §18).

POST /api/v1/auth/register  sign up: a new JOURNALIST account, signed in at once (201)
POST /api/v1/auth/token    login: email + password -> access token (+ cookies)
POST /api/v1/auth/refresh  refresh cookie -> new access token
POST /api/v1/auth/logout   delete the cookies
GET  /api/v1/auth/me       who am I?
"""

import uuid

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.problems import Problem
from app.repositories import users as users_repo
from app.schemas.auth import RegisterIn, Token, UserOut
from app.security import (
    ACCESS_COOKIE,
    REFRESH_COOKIE,
    create_token,
    decode_token,
    get_current_user,
    hash_password,
    verify_password,
)

SIGNUP_ROLE = "journalist"  # never editor/admin: those can approve and publish

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _issue_tokens(user: User, response: Response) -> Token:
    """Create both tokens; put them in httpOnly cookies (JavaScript cannot read them)."""
    s = get_settings()
    access = create_token(user, "access")
    secure = s.env != "dev"  # HTTPS-only cookies outside local dev
    response.set_cookie(ACCESS_COOKIE, access, httponly=True, secure=secure, samesite="lax",
                        max_age=s.access_token_minutes * 60, path="/")
    response.set_cookie(REFRESH_COOKIE, create_token(user, "refresh"), httponly=True,
                        secure=secure, samesite="lax", max_age=s.refresh_token_days * 86400,
                        path="/api/v1/auth")  # sent only to the auth endpoints
    return Token(access_token=access, expires_in=s.access_token_minutes * 60)


@router.post("/register", response_model=Token, status_code=status.HTTP_201_CREATED)
async def register(data: RegisterIn, response: Response,
                   db: AsyncSession = Depends(get_db)) -> Token:
    """Sign up. The new user is a journalist and is signed in at once (same cookies as login).
    Editor / admin rights are given by an admin, never chosen by the user."""
    if not get_settings().allow_signup:
        raise Problem(403, "Sign-up is closed. Ask your newsroom admin for an account.")
    if await users_repo.get_by_email(db, data.email):
        raise Problem(409, "An account with this email already exists. Sign in instead.",
                      title="Email already used", slug="email-taken")
    try:
        user = await users_repo.create(db, email=data.email, full_name=data.full_name,
                                       password_hash=hash_password(data.password),
                                       role=SIGNUP_ROLE)
        await db.commit()
    except IntegrityError:   # two sign-ups with the same email at the same moment
        await db.rollback()
        raise Problem(409, "An account with this email already exists. Sign in instead.",
                      title="Email already used", slug="email-taken") from None
    return _issue_tokens(user, response)


@router.post("/token", response_model=Token)
async def login(response: Response, form: OAuth2PasswordRequestForm = Depends(),
                db: AsyncSession = Depends(get_db)) -> Token:
    """Login. The form field "username" holds the email (OAuth2 standard)."""
    user = await users_repo.get_by_email(db, form.username)
    # Same answer for "unknown email" and "wrong password": do not tell attackers which one.
    if user is None or not verify_password(form.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong email or password",
                            headers={"WWW-Authenticate": "Bearer"})
    return _issue_tokens(user, response)


@router.post("/refresh", response_model=Token)
async def refresh(response: Response, db: AsyncSession = Depends(get_db),
                  refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE)) -> Token:
    if not refresh_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "no refresh token")
    payload = decode_token(refresh_token, "refresh")
    user = await db.get(User, uuid.UUID(payload["sub"]))
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user no longer exists")
    return _issue_tokens(user, response)  # role is read again: a role change applies here


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> User:
    return user
