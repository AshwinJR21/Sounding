"""Login and roles. The role is always looked up here, never read from a token or a request."""

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request

from app import config

NOT_LOGGED_IN = "Log in with POST /auth/login, then send the token as 'Authorization: Bearer <token>'."


def api_error(status, code, message):
    """An error in our format. main.py turns it into the response."""
    return HTTPException(status, {"code": code, "message": message})


@dataclass
class User:
    name: str
    role: str


class Auth:
    def __init__(self, secret):
        self.secret = secret
        # username -> (password hash, role). Kept in memory, so reads work while the database is down.
        self.users = {}

    async def add_user(self, db, username, password, role):
        # bcrypt is slow on purpose. In a thread, it does not stall the rest of the API.
        password_hash = await asyncio.to_thread(bcrypt.hashpw, password.encode(), bcrypt.gensalt())
        await db.save_user(username, password_hash.decode(), role)
        self.users[username] = (password_hash, role)

    async def log_in(self, username, password):
        """Returns the User, or None for a wrong username or password."""
        if username not in self.users:
            return None
        password_hash, role = self.users[username]
        try:
            correct = await asyncio.to_thread(bcrypt.checkpw, password.encode(), password_hash)
        except ValueError:  # bcrypt refuses passwords longer than 72 bytes
            return None
        return User(username, role) if correct else None

    def make_token(self, user):
        expires = datetime.now(timezone.utc) + timedelta(hours=config.TOKEN_HOURS)
        return jwt.encode({"sub": user.name, "exp": expires}, self.secret, algorithm="HS256")

    def user_for(self, token):
        """The user a token belongs to, or None if it is missing, changed or expired."""
        if not token:
            return None
        try:
            # Naming the algorithm is what refuses unsigned ("alg: none") tokens.
            claims = jwt.decode(token, self.secret, algorithms=["HS256"], options={"require": ["sub", "exp"]})
        except (jwt.PyJWTError, ValueError):
            return None
        name = claims["sub"]
        return User(name, self.users[name][1]) if name in self.users else None


def token_from(connection):
    """The Authorization header if one was sent, otherwise the cookie. Works for HTTP and WebSocket."""
    header = connection.headers.get("authorization")
    if header is None:
        return connection.cookies.get("session")
    scheme, _, token = header.partition(" ")
    return token if scheme.lower() == "bearer" else None


async def current_user(request: Request):
    user = request.app.state.auth.user_for(token_from(request))
    if user is None:
        raise api_error(401, "not_logged_in", NOT_LOGGED_IN)
    return user


def operator_to(action):
    """A dependency that lets only operators through."""
    async def check(user: User = Depends(current_user)):
        if user.role != "operator":
            raise api_error(403, "forbidden", f"Only operators can {action}.")
        return user
    return check
