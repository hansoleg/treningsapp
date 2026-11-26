"""Brukere: passord, innloggings-cookie og invitasjoner.

- Passord lagres aldri i klartekst, bare som en scrypt-hash (en langsom, saltet enveis-funksjon).
- Cookien er "brukerid.signatur". Signaturen er en HMAC av brukerid + passord-hashen med
  SESSION_SECRET, så den kan ikke forfalskes, og den slutter å virke når passordet byttes.
- Eieren (bruker 1) lages automatisk første gang, med APP_PASSWORD som passord. Eieren kan
  invitere andre med en engangslenke; den nye brukeren lager selv passord og legger inn
  sin egen Claude-nøkkel.
"""

import hashlib
import hmac
import os
import secrets

from . import climbing, db, nohang

SESSION_SECRET = os.environ.get("SESSION_SECRET", "")
AUTH_ENABLED = bool(SESSION_SECRET)  # lokalt uten SESSION_SECRET: ingen innlogging, alt er bruker 1
MIN_PASSWORD = 8


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    _, salt, digest = stored.split("$")
    test = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(test.hex(), digest)


def _signature(user: dict) -> str:
    msg = f"{user['id']}:{user['password_hash']}".encode()
    return hmac.new(SESSION_SECRET.encode(), msg, hashlib.sha256).hexdigest()


def make_token(user: dict) -> str:
    return f"{user['id']}.{_signature(user)}"


def user_from_token(token: str) -> dict | None:
    user_id, _, sig = token.partition(".")
    if not user_id.isdigit():
        return None
    user = db.get_user(int(user_id))
    if not user or not user["password_hash"] or not hmac.compare_digest(sig, _signature(user)):
        return None
    return user


def ensure_owner() -> None:
    """Første oppstart med brukere: lag eieren (bruker 1), som alle eksisterende data tilhører."""
    if db.list_users():
        return
    email = (os.environ.get("OWNER_EMAIL") or os.environ.get("REPORT_TO")
             or os.environ.get("SMTP_USER") or "eier@lokal").strip()
    password = os.environ.get("APP_PASSWORD", "")
    db.add_user(email, hash_password(password) if password else None, is_admin=True)


def invite(email: str) -> str:
    """Lager en ny bruker uten passord, og returnerer engangskoden til invitasjonslenken."""
    token = secrets.token_urlsafe(24)
    db.add_user(email, invite_token=token)
    return token


def public(user: dict) -> dict:
    """Det appen får vite om en bruker. API-nøkkelen vises bare som de siste tegnene."""
    key = user.get("api_key") or ""
    return {"id": user["id"], "email": user["email"], "is_admin": bool(user["is_admin"]),
            "api_key_hint": f"…{key[-4:]}" if key else None,
            "uses_server_key": bool(user["is_admin"] and not key),
            "invited": bool(user.get("invite_token")),
            "test_edge": user.get("test_edge") or "",
            "boulder_colors": climbing.parse_colors(user.get("boulder_colors")),
            "nohang": nohang.setup(user.get("nohang_json"))}
