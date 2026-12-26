"""
SortSense Pure-Python Server-Side Rendered (SSR) Page & HTMX Fragment Router.

Serves the entire SortSense web application directly from FastAPI on Vercel
Serverless and local uvicorn:
  - /                       Campus Homepage (content-negotiated HTML / API JSON)
  - /find-bin               Campus Bin Locator & Interactive Leaflet Map
  - /sorting-guide          Campus Sorting Guide (+ HTMX live filtering)
  - /stations/{station_id}  Live Station Detail (+ Leaflet mini-map & HTMX polling)
  - /login                  Staff Portal Sign In (Supabase Auth HttpOnly cookies)
  - /dashboard              Role-Gated Operations Console (ADMIN & JANITOR)
  - /ssr/*                  HTMX fragments & form-based Auth sign-in/sign-out
  - /icon.svg & /images/*   Static campus assets from public/
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from api.db import DatabaseUnavailableError, db
from api.services.locator import normalize_station_for_locator
from api.services.session import (
    clear_supabase_auth_cookies,
    evict_cached_session_token,
    extract_access_token_from_cookies,
    resolve_current_user_from_cookies,
    set_supabase_auth_cookie,
    sign_in_staff_with_password,
)
from api.ui.pages_dashboard import (
    render_dashboard_access_denied_page,
    render_dashboard_page,
)
from api.ui.pages_find_bin import render_find_bin_page
from api.ui.pages_guide import render_sorting_guide_page, render_sorting_guide_results
from api.ui.pages_home import (
    pick_primary_campus_station,
    render_home_category_showcase,
    render_home_page,
    render_home_walkthrough,
)
from api.ui.pages_login import render_login_page
from api.ui.pages_station import (
    render_station_compartments_fragment,
    render_station_detail_page,
)

pages_router = APIRouter()

_NO_STORE_HEADERS = {"Cache-Control": "private, no-store"}
_PUBLIC_DIR = Path(__file__).resolve().parents[2] / "public"
_IMAGES_DIR = _PUBLIC_DIR / "images"
_SSR_EXECUTOR = ThreadPoolExecutor(max_workers=4)


def _load_stations_and_user_parallel(
    cookies: Any,
) -> Tuple[List[Dict[str, Any]], int, int, Optional[str], Optional[Dict[str, Any]]]:
    """Fetch live stations and resolve auth cookie concurrently on SSR page loads."""
    fut_stations = _SSR_EXECUTOR.submit(_load_live_stations_safe)
    fut_user = _SSR_EXECUTOR.submit(resolve_current_user_from_cookies, cookies, db)
    stations, active_count, cat_count, err = fut_stations.result()
    current_user = fut_user.result()
    return stations, active_count, cat_count, err, current_user


def _load_live_stations_safe() -> Tuple[List[Dict[str, Any]], int, int, Optional[str]]:
    """Load live stations from Supabase/fixtures without crashing public pages on outage."""
    try:
        live = db.get_live_status()
        stations = [s.model_dump() for s in live.stations]
        return (
            stations,
            int(live.total_active_stations or len(stations)),
            int(live.total_waste_categories or 4),
            None,
        )
    except DatabaseUnavailableError as exc:
        return [], 0, 4, str(exc)


def _wants_html(request: Request, format_param: Optional[str] = None) -> bool:
    if format_param:
        low = format_param.strip().lower()
        if low == "html":
            return True
        if low == "json":
            return False
    accept = (request.headers.get("accept") or "").lower()
    return "text/html" in accept


def _safe_next_path(raw_next: Optional[str], default: str = "/") -> str:
    candidate = (raw_next or "").strip()
    if candidate.startswith("/") and not candidate.startswith("//") and "\\" not in candidate:
        return candidate
    return default


@pages_router.get("/")
def home_or_api_root(
    request: Request,
    step: str = Query(default="scan"),
    cat: str = Query(default="plastic"),
    format: Optional[str] = Query(default=None),
):
    """
    Content-negotiated root route:
      - Browser requests (Accept: text/html) -> Pure-Python SSR SortSense Homepage
      - API / health / TestClient requests -> JSON service metadata
    """
    if not _wants_html(request, format):
        return JSONResponse(
            {
                "message": "Welcome to SortSense API",
                "service": "SortSense Cloud API",
                "status": "running",
                "version": "1.0.0",
            }
        )

    stations, active_count, cat_count, _, current_user = _load_stations_and_user_parallel(request.cookies)
    html = render_home_page(
        stations=stations,
        total_active_stations=active_count,
        total_waste_categories=cat_count,
        active_step=step,
        selected_category=cat,
        current_user=current_user,
    )
    return HTMLResponse(content=html, status_code=200, headers=_NO_STORE_HEADERS)


@pages_router.get("/find-bin", response_class=HTMLResponse)
def find_bin_page(
    request: Request,
    category: str = Query(default="all"),
    q: str = Query(default=""),
):
    """Campus Bin Locator & Interactive Leaflet Map page in pure Python."""
    stations, _, _, error_msg, current_user = _load_stations_and_user_parallel(request.cookies)
    html = render_find_bin_page(
        stations=stations,
        initial_category=category,
        initial_query=q,
        error_message=error_msg,
        current_user=current_user,
    )
    return HTMLResponse(content=html, status_code=200, headers=_NO_STORE_HEADERS)


@pages_router.get("/sorting-guide", response_class=HTMLResponse)
def sorting_guide_page(
    request: Request,
    query: str = Query(default=""),
    category: Optional[str] = Query(default=None),
):
    """Campus Sorting Guide page with server-side filtering and HTMX live search."""
    current_user = resolve_current_user_from_cookies(request.cookies, db_manager=db)
    return HTMLResponse(
        content=render_sorting_guide_page(
            query=query,
            category=category,
            current_user=current_user,
        ),
        status_code=200,
        headers=_NO_STORE_HEADERS,
    )


@pages_router.get("/ssr/sorting-guide/cards", response_class=HTMLResponse)
def sorting_guide_cards_fragment(
    query: str = Query(default=""),
    category: Optional[str] = Query(default=None),
):
    """HTMX partial returning filtered sorting guide toolbar and cards."""
    return HTMLResponse(
        content=render_sorting_guide_results(query=query, category=category).render(),
        status_code=200,
        headers=_NO_STORE_HEADERS,
    )


@pages_router.get("/stations/{station_id}", response_class=HTMLResponse)
def station_detail_page(request: Request, station_id: str):
    """Live Station Detail page with Leaflet mini-map and HTMX 5s compartment polling."""
    stations, _, _, error_msg, current_user = _load_stations_and_user_parallel(request.cookies)
    if error_msg:
        return HTMLResponse(
            content=render_station_detail_page(
                station_id=station_id,
                error_message=error_msg,
                current_user=current_user,
            ),
            status_code=200,
            headers=_NO_STORE_HEADERS,
        )

    match = next((s for s in stations if s.get("station_id") == station_id), None)
    if match is None:
        return HTMLResponse(
            content=render_station_detail_page(
                station_id=station_id,
                station=None,
                current_user=current_user,
            ),
            status_code=404,
            headers=_NO_STORE_HEADERS,
        )

    normalized = normalize_station_for_locator(match)
    return HTMLResponse(
        content=render_station_detail_page(
            station_id=station_id,
            station=normalized,
            current_user=current_user,
        ),
        status_code=200,
        headers=_NO_STORE_HEADERS,
    )


@pages_router.get("/ssr/stations/{station_id}/compartments", response_class=HTMLResponse)
def station_compartments_fragment(station_id: str):
    """HTMX live auto-refresh fragment for station compartment fill bars."""
    stations, _, _, error_msg = _load_live_stations_safe()
    if error_msg:
        return HTMLResponse(
            content=(
                '<section id="station-compartments-live" class="rounded-xl border border-[#FADAD7] bg-white p-6 text-xs text-[#C84F49]">'
                "Telemetry service temporarily unavailable. Retrying automatically…"
                "</section>"
            ),
            status_code=200,
            headers=_NO_STORE_HEADERS,
        )

    match = next((s for s in stations if s.get("station_id") == station_id), None)
    if match is None:
        return HTMLResponse(
            content=(
                '<section id="station-compartments-live" class="rounded-xl border border-[#DCE5DC] bg-white p-6 text-xs text-[#65736A]">'
                "Station no longer active."
                "</section>"
            ),
            status_code=404,
            headers=_NO_STORE_HEADERS,
        )

    normalized = normalize_station_for_locator(match)
    return HTMLResponse(
        content=render_station_compartments_fragment(normalized).render(),
        status_code=200,
        headers=_NO_STORE_HEADERS,
    )


@pages_router.get("/ssr/home/walkthrough", response_class=HTMLResponse)
def home_walkthrough_fragment(step: str = Query(default="scan")):
    """HTMX partial swapping the 3-step SortSense hardware walkthrough tab & stage."""
    primary_raw = None
    primary_norm = None
    if (step or "").strip().lower() == "locate":
        stations, _, _, _ = _load_live_stations_safe()
        primary_raw = pick_primary_campus_station(stations)
        primary_norm = normalize_station_for_locator(primary_raw) if primary_raw else None
    node = render_home_walkthrough(
        active_step=step,
        primary_raw=primary_raw,
        primary_norm=primary_norm,
    )
    return HTMLResponse(content=node.render(), status_code=200, headers=_NO_STORE_HEADERS)


@pages_router.get("/ssr/home/category", response_class=HTMLResponse)
def home_category_fragment(cat: str = Query(default="plastic")):
    """HTMX partial swapping the 'What are you holding?' category showcase panel."""
    return HTMLResponse(
        content=render_home_category_showcase(selected_slug=cat).render(),
        status_code=200,
        headers=_NO_STORE_HEADERS,
    )


@pages_router.get("/login")
def login_page(
    request: Request,
    next: Optional[str] = Query(default="/dashboard"),
):
    """Staff Portal Sign In page; redirects already-authenticated staff to /dashboard."""
    safe_next = _safe_next_path(next, default="/dashboard")
    current_user = resolve_current_user_from_cookies(request.cookies, db_manager=db)
    if current_user and current_user.get("is_staff"):
        return RedirectResponse(url=safe_next, status_code=303, headers=_NO_STORE_HEADERS)

    return HTMLResponse(
        content=render_login_page(next_path=safe_next),
        status_code=200,
        headers=_NO_STORE_HEADERS,
    )


@pages_router.post("/ssr/auth/sign-in")
async def ssr_sign_in(request: Request):
    """Authenticate staff via Supabase Auth and set HttpOnly session cookie."""
    body_bytes = await request.body()
    parsed = parse_qs(body_bytes.decode("utf-8", errors="ignore"))
    email = (parsed.get("email") or [""])[0].strip()
    password = (parsed.get("password") or [""])[0]
    raw_next = (parsed.get("next") or ["/dashboard"])[0]
    safe_next = _safe_next_path(raw_next, default="/dashboard")

    try:
        session_payload, user_info = sign_in_staff_with_password(
            email=email,
            password=password,
            db_manager=db,
        )
    except ValueError as exc:
        return HTMLResponse(
            content=render_login_page(
                error_message=str(exc),
                email_value=email,
                next_path=safe_next,
            ),
            status_code=401,
            headers=_NO_STORE_HEADERS,
        )

    target = safe_next if user_info.get("is_staff") else "/dashboard"
    resp = RedirectResponse(url=target, status_code=303, headers=_NO_STORE_HEADERS)
    set_supabase_auth_cookie(
        resp,
        session_payload,
        supabase_url=getattr(db, "supabase_url", None),
    )
    return resp


@pages_router.post("/ssr/auth/sign-out")
async def ssr_sign_out(request: Request, next: Optional[str] = Query(default=None)):
    """Clear Supabase SSR auth cookies and redirect safely back to the requested page."""
    raw_next = next
    if not raw_next:
        try:
            body_bytes = await request.body()
            parsed = parse_qs(body_bytes.decode("utf-8", errors="ignore"))
            if parsed.get("next"):
                raw_next = parsed["next"][0]
        except Exception:
            raw_next = None

    target = _safe_next_path(raw_next, default="/")
    tok = extract_access_token_from_cookies(
        request.cookies,
        supabase_url=getattr(db, "supabase_url", None),
    )
    if tok:
        evict_cached_session_token(tok)
        if hasattr(db, "evict_session_token"):
            db.evict_session_token(tok)
    resp = RedirectResponse(url=target, status_code=303, headers=_NO_STORE_HEADERS)
    clear_supabase_auth_cookies(
        resp,
        request.cookies,
        supabase_url=getattr(db, "supabase_url", None),
    )
    return resp


def _render_dashboard_response(request: Request):
    current_user = resolve_current_user_from_cookies(request.cookies, db_manager=db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=303, headers=_NO_STORE_HEADERS)

    if not current_user.get("is_staff"):
        return HTMLResponse(
            content=render_dashboard_access_denied_page(
                reason=(
                    "Your account is signed in, but it does not have an active ADMIN or JANITOR "
                    "profile in SortSense. Please contact campus facilities administration."
                ),
                current_user=current_user,
            ),
            status_code=403,
            headers=_NO_STORE_HEADERS,
        )

    return HTMLResponse(
        content=render_dashboard_page(current_user=current_user),
        status_code=200,
        headers=_NO_STORE_HEADERS,
    )


@pages_router.get("/dashboard")
def dashboard_page(request: Request):
    """Role-gated SortSense Operations Console (ADMIN & JANITOR)."""
    return _render_dashboard_response(request)


@pages_router.get("/dashboard/{subpath:path}")
def dashboard_subpage(request: Request, subpath: str):
    """Catch-all for /dashboard/* paths rendered inside the Operations Console."""
    return _render_dashboard_response(request)


# ---------------------------------------------------------
# Static Assets (public/icon.svg & public/images/*)
# ---------------------------------------------------------

@pages_router.get("/favicon.ico")
def redirect_favicon():
    return RedirectResponse(url="/icon.svg", status_code=302)


@pages_router.get("/icon.svg")
def serve_favicon_svg():
    icon_path = _PUBLIC_DIR / "icon.svg"
    if not icon_path.is_file():
        raise HTTPException(status_code=404, detail="Icon not found.")
    return FileResponse(
        icon_path,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@pages_router.get("/images/{file_path:path}")
def serve_public_image(file_path: str):
    if not _IMAGES_DIR.is_dir():
        raise HTTPException(status_code=404, detail="Image not found.")
    try:
        candidate = (_IMAGES_DIR / file_path).resolve()
        images_root = _IMAGES_DIR.resolve()
        candidate.relative_to(images_root)
    except Exception:
        raise HTTPException(status_code=404, detail="Image not found.")

    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="Image not found.")
    return FileResponse(
        candidate,
        headers={"Cache-Control": "public, max-age=86400"},
    )
