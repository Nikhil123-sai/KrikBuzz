"""Password hashing and signed, expiring bearer tokens (HS256)."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from backend.krikbuzz.core.config import DATA_DIR, VERCEL, DATABASE_URL

def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return salt.hex() + ":" + digest.hex()

def verify_password(password, stored):
    try:
        salt, expected = stored.split(":")
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, TypeError):
        return False

def get_secret():
    value = os.getenv("JWT_SECRET")
    if value:
        if len(value) < 32:
            raise RuntimeError("JWT_SECRET must contain at least 32 characters")
        return value.encode()
    if VERCEL or DATABASE_URL:
        raise RuntimeError("Set a shared JWT_SECRET of at least 32 characters in the deployment environment")
    path = DATA_DIR / ".jwt-secret"
    try:
        with open(path, "xb") as f:
            os.chmod(path, 0o600)
            f.write(secrets.token_hex(32).encode())
    except FileExistsError:
        pass
    secret=path.read_bytes()
    if len(secret)<32:
        raise RuntimeError("Local signing secret is invalid; rotate it safely before starting")
    return secret

def b64(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()

def unb64(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

def issue_token(user_id):
    header = b64(b'{"alg":"HS256","typ":"JWT"}')
    payload = b64(json.dumps({"sub":str(user_id),"exp":int(time.time())+86400}).encode())
    message = f"{header}.{payload}"
    signature = b64(hmac.new(get_secret(), message.encode(), hashlib.sha256).digest())
    return f"{message}.{signature}"

def decode_token(token):
    try:
        header, payload, signature = token.split(".")
        if json.loads(unb64(header)) != {"alg":"HS256","typ":"JWT"}:
            return None
        expected = b64(hmac.new(get_secret(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            return None
        data = json.loads(unb64(payload))
        if data["exp"] <= time.time():
            return None
        return int(data["sub"])
    except (ValueError, TypeError, KeyError, UnicodeError):
        return None
