import hmac
import secrets

from django.core.cache import caches

from apps.users import mattermost

CODE_TTL_SECONDS = 600


def _key(username):
    return f"mm_verify:{username}"


def save(username, code):
    caches["verification"].set(_key(username), code, CODE_TTL_SECONDS)


def match(username, code):
    issued = caches["verification"].get(_key(username))
    return issued is not None and hmac.compare_digest(issued.encode(), code.encode())


def discard(username):
    caches["verification"].delete(_key(username))


def send_code(username):
    code = f"{secrets.randbelow(1_000_000):06d}"
    save(username, code)
    try:
        mattermost.send_dm(username, f"[SSAFY WORLD] 인증 코드: {code} ({CODE_TTL_SECONDS // 60}분간 유효)")
    except mattermost.MattermostUnavailable:
        discard(username)
        raise
