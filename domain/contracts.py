"""Validate local references, language pairs and visible calendar conventions."""
import json
import re
import unicodedata
from hashlib import sha256

from runtime.errors import BusinessError

JURISDICTIONS = {"harbor", "inland", "travel"}
LANGUAGES = {"zh", "en", "ja"}
ACTIONS = {"air", "brush", "solvent", "rinse", "press"}
FIBERS = {"linen", "cotton", "silk", "wool", "mixed"}


def word(body, key, *, minimum=1, maximum=250):
    value = body.get(key)
    if not isinstance(value, str):
        raise BusinessError(f"{key} must be text", 422)
    value = unicodedata.normalize("NFKC", value).strip()
    if not minimum <= len(value) <= maximum or any(ord(char) < 32 for char in value):
        raise BusinessError(f"{key} has an invalid text length or control characters", 422)
    return value


def reference(body, key):
    value = word(body, key, minimum=3, maximum=36)
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{2,35}", value):
        raise BusinessError(f"{key} must be an uppercase intake reference", 422)
    return value


def choice(body, key, permitted):
    value = word(body, key, maximum=25)
    if value not in permitted:
        raise BusinessError(f"{key} is outside the controlled vocabulary", 422)
    return value


def integer(body, key, low, high):
    value = body.get(key)
    if type(value) is not int or not low <= value <= high:
        raise BusinessError(f"{key} must be a supported integer", 422)
    return value


def packed(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return sha256(packed(value).encode()).hexdigest()


def found(conn, statement, args, message, code="missing"):
    row = conn.execute(statement, args).fetchone()
    if row is None:
        raise BusinessError(message, 404, code=code)
    return dict(row)
