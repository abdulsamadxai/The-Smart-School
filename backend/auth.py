import os
import secrets
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

load_dotenv()

security = HTTPBasic()

# Legacy single admin (kept for backward compatibility / other admin features)
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "changeme")

# Director
DIRECTOR_USERNAME = os.getenv("DIRECTOR_USERNAME", "director")
DIRECTOR_PASSWORD = os.getenv("DIRECTOR_PASSWORD", "director2025")



def _require_strong_passwords_in_production():
    """Refuse to boot in production with the well-known default passwords.

    Local development (no ENVIRONMENT=production) keeps the defaults so the
    app still runs out of the box. Set ENVIRONMENT=production on the host
    and provide real passwords via env vars.
    """
    if os.getenv("ENVIRONMENT", "").lower() != "production":
        return
    defaults = {
        "ADMIN_PASSWORD": ("admin", "changeme"),
        "DIRECTOR_PASSWORD": ("director", "director2025"),
    }
    users = {
        "ADMIN_PASSWORD": ADMIN_USERNAME,
        "DIRECTOR_PASSWORD": DIRECTOR_USERNAME,
    }
    for var, (user, password) in defaults.items():
        if users[var] == user and os.getenv(var, password) == password:
            raise RuntimeError(
                f"Refusing to start in production with the default {var}. "
                f"Set a strong {var} (and {var.replace('_PASSWORD', '_USERNAME')} "
                f"if needed) in the environment."
            )


_require_strong_passwords_in_production()


def _match(a: str, b: str) -> bool:
    return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def get_role(credentials: HTTPBasicCredentials) -> str:
    """Return the role string for valid credentials, or raise 401."""
    u, p = credentials.username, credentials.password

    if _match(u, ADMIN_USERNAME) and _match(p, ADMIN_PASSWORD):
        return "admin"
    if _match(u, DIRECTOR_USERNAME) and _match(p, DIRECTOR_PASSWORD):
        return "director"

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid username or password",
        headers={"WWW-Authenticate": "Basic"},
    )


def verify_credentials(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    """
    Validates HTTP Basic Auth credentials.
    Accepts admin and director credentials.
    Returns the role string.
    """
    return get_role(credentials)


def verify_read_access(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    """Read-only endpoints available to both Admin and Director."""
    return get_role(credentials)


def verify_admin(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    """Mutating endpoints are Admin-only; Director is read-only."""
    role = get_role(credentials)
    if role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin credentials required. Director access is read-only.",
            headers={"WWW-Authenticate": "Basic"},
        )
    return role


def verify_director(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    """
    Strictly validates Director credentials only. Used for Director-only endpoints.
    """
    role = get_role(credentials)
    if role != "director":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Director credentials required",
            headers={"WWW-Authenticate": "Basic"},
        )
    return role
