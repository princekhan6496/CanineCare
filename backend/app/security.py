from datetime import datetime, timedelta, timezone
import jwt, uuid
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from app.core.config import settings
from app.db import get_db
from app.models import User

hasher = PasswordHasher()
bearer = HTTPBearer()

def hash_password(password: str) -> str:
    return hasher.hash(password)

def verify_password(password: str, encoded: str) -> bool:
    try:
        return hasher.verify(encoded, password)
    except VerifyMismatchError:
        return False

def issue_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user.id), "role": user.role, "iss": settings.jwt_issuer,
               "iat": now, "exp": now + timedelta(minutes=settings.access_token_minutes)}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")

def current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    try:
        data = jwt.decode(credentials.credentials, settings.jwt_secret,
                          algorithms=["HS256"], issuer=settings.jwt_issuer)
        user = db.get(User, uuid.UUID(data["sub"]))
        if not user or not user.is_active:
            raise ValueError("inactive")
        return user
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired access token")

def require_roles(*roles):
    def guard(user: User = Depends(current_user)):
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user
    return guard
