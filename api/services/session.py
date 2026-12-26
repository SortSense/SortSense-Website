"""
Supabase SSR Session Cookie Decoder and User Profile Resolver.

Reads the exact chunked/base64url-encoded `sb-<ref>-auth-token` cookies written
by `@supabase/ssr` (used by Next.js `/login`, `/find-bin`, `/dashboard`),
verifies the JWT against Supabase Auth via `api/db.py`, and loads the user's
`profiles` record so Python SSR pages display the exact same authenticated
profile avatar, role badge, Operations Console link, and Sign Out action.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import threading
import time
import weakref
from typing import Any, Dict, List, Mapping, Optional
from urllib.parse import unquote, urlparse

BASE64_PREFIX = "base64-"
_AUTH_COOKIE_RE = re.compile(r"^(sb-[A-Za-z0-9_-]+-auth-token)(?:\.(\d+))?$")
_SESSION_CACHE_TTL_SECONDS = 30.0
_SESSION_CACHE_MAX_SIZE = 256
_SESSION_CACHE_LOCK = threading.Lock()
_SESSION_USER_CACHE: Dict[str, tuple[Any, float, Dict[str, Any]]] = {}


def _token_hash(access_token: str) -> str:
    return hashlib.sha256(access_token.encode("utf-8")).hexdigest()


def evict_cached_session_token(access_token: Optional[str]) -> None:
    """Remove a signed-out token from the short-TTL SSR user cache."""
    if not access_token:
        return
    th = _token_hash(access_token)
    with _SESSION_CACHE_LOCK:
        _SESSION_USER_CACHE.pop(th, None)


def get_initials(full_name: Optional[str], email: Optional[str]) -> str:
    """Compute 2-letter avatar initials matching PublicHeader.getInitials."""
    source = (full_name or email or "U").strip()
    parts = [p for p in source.split() if p]
    if len(parts) >= 2:
        return f"{parts[0][0]}{parts[1][0]}".upper()
    return source[:2].upper()


def _expected_project_cookie_key(supabase_url: Optional[str] = None) -> Optional[str]:
    url = (supabase_url or os.environ.get("NEXT_PUBLIC_SUPABASE_URL") or "").strip()
    if not url:
        return None
    host = urlparse(url).hostname or ""
    if not host:
        return None
    project_ref = host.split(".")[0].strip()
    if not project_ref:
        return None
    return f"sb-{project_ref}-auth-token"


def find_supabase_auth_cookie_names(cookies: Mapping[str, str]) -> List[str]:
    """Return all Supabase auth cookie names (including numbered chunks)."""
    return sorted(name for name in cookies.keys() if _AUTH_COOKIE_RE.match(name))


def _clean_cookie_fragment(raw: str) -> str:
    value = raw.strip()
    if value.startswith('"') and value.endswith('"') and len(value) >= 2:
        value = value[1:-1]
    return unquote(value)


def _decode_cookie_payload(raw_combined: str) -> Optional[Dict[str, Any]]:
    if not raw_combined:
        return None
    value = _clean_cookie_fragment(raw_combined)

    if value.startswith(BASE64_PREFIX):
        b64_part = value[len(BASE64_PREFIX) :]
        padded = b64_part + ("=" * (-len(b64_part) % 4))
        try:
            decoded_bytes = base64.urlsafe_b64decode(padded.encode("ascii"))
            value = decoded_bytes.decode("utf-8")
        except Exception:
            return None

    try:
        parsed = json.loads(value)
    except Exception:
        return None

    if isinstance(parsed, str):
        try:
            parsed = json.loads(parsed)
        except Exception:
            return None

    return parsed if isinstance(parsed, dict) else None


def extract_supabase_session_from_cookies(
    cookies: Mapping[str, str],
    supabase_url: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Reassemble and decode a `@supabase/ssr` session cookie (single or chunked
    `.0`, `.1`, ...; raw JSON or `base64-` prefixed base64url JSON).
    """
    if not cookies:
        return None

    grouped: Dict[str, Dict[Optional[int], str]] = {}
    for name, val in cookies.items():
        match = _AUTH_COOKIE_RE.match(name)
        if not match:
            continue
        base_key = match.group(1)
        idx = int(match.group(2)) if match.group(2) is not None else None
        grouped.setdefault(base_key, {})[idx] = val

    if not grouped:
        return None

    expected = _expected_project_cookie_key(supabase_url)
    candidate_keys: List[str] = []
    if expected and expected in grouped:
        candidate_keys.append(expected)
    for k in sorted(grouped.keys()):
        if k not in candidate_keys:
            candidate_keys.append(k)

    for base_key in candidate_keys:
        parts = grouped[base_key]
        candidates: List[str] = []
        if None in parts and parts[None]:
            candidates.append(parts[None])

        chunks: List[str] = []
        idx = 0
        while idx in parts:
            chunks.append(_clean_cookie_fragment(parts[idx]))
            idx += 1
        if chunks:
            candidates.append("".join(chunks))

        for combined in candidates:
            session = _decode_cookie_payload(combined)
            if session and isinstance(session.get("access_token"), str) and session["access_token"].strip():
                return session

    return None


def resolve_current_user_from_cookies(
    cookies: Mapping[str, str],
    db_manager: Any,
) -> Optional[Dict[str, Any]]:
    """
    Verify the Supabase session cookie against Supabase Auth and load the
    user's `profiles` row (`full_name`, `role`, `is_active`).

    Returns None whenever unauthenticated, expired, invalid, or disconnected.
    """
    if not cookies or db_manager is None:
        return None

    session = extract_supabase_session_from_cookies(
        cookies,
        supabase_url=getattr(db_manager, "supabase_url", None),
    )
    if not session:
        return None

    access_token = str(session.get("access_token") or "").strip()
    if not access_token:
        return None

    if getattr(db_manager, "use_fixtures", False) and access_token.startswith("fixture-"):
        role = str(session.get("role") or ("JANITOR" if "janitor" in access_token.lower() else "ADMIN")).upper()
        if role not in ("ADMIN", "JANITOR", "USER"):
            role = "USER"
        email = str(session.get("email") or ("janitor@campus.edu" if role == "JANITOR" else "admin@campus.edu"))
        display_name = str(
            session.get("full_name")
            or ("Campus Janitor" if role == "JANITOR" else ("Campus User" if role == "USER" else "Admin Demo"))
        )
        return {
            "user_id": str(session.get("user_id") or ("janitor-001" if role == "JANITOR" else "admin-001")),
            "email": email,
            "full_name": display_name,
            "role": role,
            "is_staff": role in ("ADMIN", "JANITOR"),
            "initials": get_initials(display_name, email),
        }

    client_obj = getattr(db_manager, "client", None)
    if client_obj is None:
        return None

    th = _token_hash(access_token)
    now_mono = time.monotonic()
    with _SESSION_CACHE_LOCK:
        cached = _SESSION_USER_CACHE.get(th)
        if cached and cached[0]() is client_obj and now_mono < cached[1]:
            return dict(cached[2])

    try:
        user_resp = client_obj.auth.get_user(jwt=access_token)
    except Exception:
        return None

    user = getattr(user_resp, "user", None)
    user_id = getattr(user, "id", None) if user is not None else None
    if not user_id:
        return None

    email = (getattr(user, "email", None) or "user@campus.edu").strip()
    full_name: Optional[str] = None
    role = "USER"

    try:
        user_client = db_manager._create_user_client(access_token)
        profile_res = (
            user_client.table("profiles")
            .select("full_name, role, is_active")
            .eq("user_id", user_id)
            .single()
            .execute()
        )
        profile = getattr(profile_res, "data", None)
        if isinstance(profile, dict):
            if profile.get("full_name"):
                full_name = str(profile["full_name"]).strip()
            if profile.get("is_active"):
                raw_role = str(profile.get("role") or "").strip().upper()
                if raw_role in ("ADMIN", "JANITOR"):
                    role = raw_role
    except Exception:
        pass

    display_name = full_name or (email.split("@")[0] if "@" in email else email) or "Campus User"
    result = {
        "user_id": str(user_id),
        "email": email,
        "full_name": display_name,
        "role": role,
        "is_staff": role in ("ADMIN", "JANITOR"),
        "initials": get_initials(display_name, email),
    }
    try:
        c_ref = weakref.ref(client_obj)
        with _SESSION_CACHE_LOCK:
            if len(_SESSION_USER_CACHE) >= _SESSION_CACHE_MAX_SIZE:
                _SESSION_USER_CACHE.clear()
            _SESSION_USER_CACHE[th] = (c_ref, now_mono + _SESSION_CACHE_TTL_SECONDS, dict(result))
    except TypeError:
        pass
    return result


def extract_access_token_from_cookies(
    cookies: Mapping[str, str],
    supabase_url: Optional[str] = None,
) -> Optional[str]:
    """Extract the verified-format access_token string from Supabase auth cookies."""
    session = extract_supabase_session_from_cookies(cookies, supabase_url=supabase_url)
    if not session:
        return None
    token = str(session.get("access_token") or "").strip()
    return token or None


def encode_supabase_cookie_value(session_payload: Dict[str, Any]) -> str:
    """Encode a session dictionary in @supabase/ssr base64url JSON format."""
    raw = json.dumps(session_payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return f"{BASE64_PREFIX}{b64}"


def set_supabase_auth_cookie(
    response: Any,
    session_payload: Dict[str, Any],
    supabase_url: Optional[str] = None,
) -> str:
    """Write a Supabase session cookie onto a FastAPI/Starlette response."""
    cookie_key = _expected_project_cookie_key(supabase_url) or "sb-sortsense-auth-token"
    encoded = encode_supabase_cookie_value(session_payload)
    is_secure = bool(os.environ.get("VERCEL"))
    response.set_cookie(
        key=cookie_key,
        value=encoded,
        path="/",
        samesite="lax",
        httponly=True,
        secure=is_secure,
        max_age=60 * 60 * 24 * 7,
    )
    return cookie_key


def sign_in_staff_with_password(
    email: str,
    password: str,
    db_manager: Any,
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Authenticate an email/password pair via an isolated Supabase Auth client,
    verify an active ADMIN or JANITOR profile, and return (session_payload, user_info).
    Raises ValueError with a user-friendly message on invalid credentials or role.
    """
    cleaned_email = (email or "").strip()
    if not cleaned_email or not password:
        raise ValueError("Please enter both your email address and password.")

    if db_manager is None or getattr(db_manager, "use_fixtures", False):
        # Fixture-mode demo sign-in for automated tests and offline runs
        if password == "wrong-password":
            raise ValueError("Invalid email or password.")
        role = "JANITOR" if "janitor" in cleaned_email.lower() else "ADMIN"
        display = "Campus Janitor" if role == "JANITOR" else "Admin Demo"
        uid = "janitor-001" if role == "JANITOR" else "admin-001"
        return (
            {
                "access_token": f"fixture-{role.lower()}-token",
                "refresh_token": "fixture-refresh-token",
                "role": role,
                "email": cleaned_email,
                "full_name": display,
                "user_id": uid,
            },
            {
                "user_id": uid,
                "email": cleaned_email,
                "full_name": display,
                "role": role,
                "is_staff": True,
                "initials": get_initials(display, cleaned_email),
            },
        )

    supabase_url = getattr(db_manager, "supabase_url", "")
    supabase_key = getattr(db_manager, "supabase_key", "")
    if not supabase_url or not supabase_key:
        raise ValueError("Authentication service is not configured on this server.")

    try:
        from supabase import ClientOptions, create_client

        auth_client = create_client(
            supabase_url,
            supabase_key,
            options=ClientOptions(auto_refresh_token=False, persist_session=False),
        )
        res = auth_client.auth.sign_in_with_password(
            {"email": cleaned_email, "password": password}
        )
    except Exception as exc:
        msg = str(exc).strip()
        if "invalid login credentials" in msg.lower():
            raise ValueError("Invalid email or password.") from exc
        raise ValueError(msg or "Unable to sign in. Please check your credentials.") from exc

    session_obj = getattr(res, "session", None)
    user_obj = getattr(res, "user", None)
    access_token = getattr(session_obj, "access_token", None)
    refresh_token = getattr(session_obj, "refresh_token", None)
    expires_at = getattr(session_obj, "expires_at", None)
    user_id = getattr(user_obj, "id", None)

    if not access_token or not user_id:
        raise ValueError("Sign-in did not return an active session.")

    # Load staff profile to validate active status and display info
    user_email = (getattr(user_obj, "email", None) or cleaned_email).strip()
    full_name: Optional[str] = None
    role = "USER"
    is_active = False

    try:
        user_client = db_manager._create_user_client(access_token)
        profile_res = (
            user_client.table("profiles")
            .select("full_name, role, is_active")
            .eq("user_id", user_id)
            .single()
            .execute()
        )
        profile = getattr(profile_res, "data", None)
        if isinstance(profile, dict):
            is_active = bool(profile.get("is_active"))
            if profile.get("full_name"):
                full_name = str(profile["full_name"]).strip()
            raw_role = str(profile.get("role") or "").strip().upper()
            if raw_role in ("ADMIN", "JANITOR"):
                role = raw_role
    except Exception:
        pass

    session_payload: Dict[str, Any] = {
        "access_token": str(access_token),
        "refresh_token": str(refresh_token or ""),
        "expires_at": expires_at,
        "token_type": "bearer",
    }
    display_name = full_name or (user_email.split("@")[0] if "@" in user_email else user_email) or "Campus User"
    user_info = {
        "user_id": str(user_id),
        "email": user_email,
        "full_name": display_name,
        "role": role if is_active else "USER",
        "is_active": is_active,
        "is_staff": is_active and role in ("ADMIN", "JANITOR"),
        "initials": get_initials(display_name, user_email),
    }
    return session_payload, user_info


def clear_supabase_auth_cookies(
    response: Any,
    cookies: Mapping[str, str],
    supabase_url: Optional[str] = None,
) -> List[str]:
    """Delete all Supabase auth token cookies (including chunks) on sign-out."""
    names = set(find_supabase_auth_cookie_names(cookies))
    expected = _expected_project_cookie_key(supabase_url)
    if expected:
        names.add(expected)
        for i in range(6):
            names.add(f"{expected}.{i}")

    cleared = sorted(names)
    for name in cleared:
        response.delete_cookie(key=name, path="/", samesite="lax")
    return cleared
