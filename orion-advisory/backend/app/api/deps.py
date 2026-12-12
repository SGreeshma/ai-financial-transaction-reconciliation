from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import entities as m
from ..models.db import get_session
from ..security import auth

# "function" scope commits before the response is sent, so a client never reads stale data.
Db = Depends(get_session, scope="function")


def current_user(authorization: str = Header(default=""), session: Session = Db) -> dict:
    username = auth.read_token(authorization.removeprefix("Bearer ").strip())
    user = username and session.scalar(select(m.User).where(m.User.username == username, m.User.active.is_(True)))
    if not user:
        raise HTTPException(401, "sign in required")
    return {"id": user.id, "username": user.username, "display_name": user.display_name,
            "roles": auth.roles_of(session, user.id)}


User = Depends(current_user)


def require(*roles):
    def check(user: dict = User) -> dict:
        if not set(roles) & set(user["roles"]):
            raise HTTPException(403, f"requires role: {' or '.join(roles)}")
        return user

    return Depends(check)
