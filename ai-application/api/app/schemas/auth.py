"""What the auth endpoints return (Pydantic). The password hash is never part of a response."""

import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


class RegisterIn(BaseModel):
    """Sign-up form. No role here: a new account is always a journalist."""

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # build it directly from a User row

    id: uuid.UUID
    email: str
    full_name: str
    role: str
