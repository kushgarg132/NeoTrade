"""RFC 6238 TOTP (SHA-1, 30 s, 6 digits): the code an authenticator app shows,
made from the same base32 secret, so a stored secret can log in unattended
(backend/engine/autorun.py::_auto_logins). Stdlib only."""

import base64
import hashlib
import hmac
import struct
import time
from typing import Optional


def normalize_secret(secret: str) -> str:
    """The secret as pasted (spaces, lower case, no padding) -> canonical
    base32. Raises ValueError when it is not a base32 secret."""
    clean = secret.replace(" ", "").replace("-", "").upper().rstrip("=")
    if not clean:
        raise ValueError("TOTP secret is empty")
    base64.b32decode(clean + "=" * (-len(clean) % 8), casefold=False)  # raises binascii.Error (a ValueError)
    return clean


def totp_now(secret: str, at: Optional[float] = None) -> str:
    key = base64.b32decode((s := normalize_secret(secret)) + "=" * (-len(s) % 8))
    counter = int((time.time() if at is None else at) // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{code % 1_000_000:06d}"
