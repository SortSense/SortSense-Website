"""
Reusable Pure-Python UI Components & Metadata for the SortSense Operations Console.

Provides typed Python builders for the Operations Console header, role/status
badges, tab navigation, category/threshold metadata, and inline Lucide-style
SVG icons used across Overview, Priority Queue, Station Management (Registry,
Campus Station Fleet, Station Inspector, Hardware Diagnostics), Staff Areas,
Student Sorting Behavior Analytics, and Disposal History.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from api.ui import icons
from api.ui.html import (
    Node,
    RawHTML,
    button,
    div,
    form,
    h1,
    h2,
    input_el,
    main_el,
    option,
    p,
    raw,
    section,
    select,
    span,
    strong,
)
from api.ui.layout import render_page_shell

COMPARTMENT_SLUGS: Tuple[str, ...] = ("plastic", "paper", "metal", "general")

COMPARTMENT_META: Dict[str, Dict[str, str]] = {
    "plastic": {
        "label": "Plastic",
        "color": "#38A6A0",
        "bg_soft": "#E9F6F5",
    },
    "paper": {
        "label": "Paper",
        "color": "#D49A3A",
        "bg_soft": "#FCF5E9",
    },
    "metal": {
        "label": "Metal",
        "color": "#71849A",
        "bg_soft": "#F0F3F7",
    },
    "general": {
        "label": "General Waste",
        "color": "#776F68",
        "bg_soft": "#F4F2F0",
    },
}

FLEET_FILTER_OPTIONS: List[Dict[str, str]] = [
    {"id": "all", "label": "All"},
    {"id": "green", "label": "Normal (<60%)"},
    {"id": "yellow", "label": "Warning (60–84%)"},
    {"id": "red", "label": "Critical (≥85%)"},
]

ADMIN_TABS: List[Tuple[str, str, str]] = [
    ("overview", "Overview", "layout"),
    ("priority", "Priority Queue", "alert"),
    ("stations", "Station Management", "radio"),
    ("staff-areas", "Staff Areas", "users"),
    ("analytics", "Analytics", "chart"),
    ("disposal-history", "Disposal History", "file"),
]

JANITOR_TABS: List[Tuple[str, str, str]] = [
    ("overview", "Overview", "layout"),
    ("priority", "Priority Queue", "alert"),
]


def _tab_svg(kind: str, size: int = 14) -> RawHTML:
    """Return compact stroke SVG icons for Operations Console navigation tabs."""
    paths_map = {
        "layout": (
            '<rect width="7" height="9" x="3" y="3" rx="1"/>'
            '<rect width="7" height="5" x="14" y="3" rx="1"/>'
            '<rect width="7" height="9" x="14" y="12" rx="1"/>'
            '<rect width="7" height="5" x="3" y="16" rx="1"/>'
        ),
        "alert": (
            '<polygon points="7.86 2 16.14 2 22 7.86 22 16.14 16.14 22 7.86 22 2 16.14 2 7.86 7.86 2"/>'
            '<line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/>'
        ),
        "radio": (
            '<path d="M4.9 19.1C1 15.2 1 8.8 4.9 4.9"/>'
            '<path d="M7.8 16.2c-2.3-2.3-2.3-6.1 0-8.5"/>'
            '<circle cx="12" cy="12" r="2"/>'
            '<path d="M16.2 7.8c2.3 2.3 2.3 6.1 0 8.5"/>'
            '<path d="M19.1 4.9C23 8.8 23 15.1 19.1 19"/>'
        ),
        "users": (
            '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/>'
            '<circle cx="9" cy="7" r="4"/>'
            '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/>'
            '<path d="M16 3.13a4 4 0 0 1 0 7.75"/>'
        ),
        "chart": (
            '<path d="M3 3v18h18"/>'
            '<path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>'
        ),
        "file": (
            '<path d="M4 22h14a2 2 0 0 0 2-2V7l-5-5H6a2 2 0 0 0-2 2v4"/>'
            '<path d="M14 2v4a2 2 0 0 0 2 2h4"/>'
            '<path d="m3 15 2 2 4-4"/>'
        ),
    }
    inner = paths_map.get(kind, paths_map["layout"])
    return raw(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round" class="shrink-0" aria-hidden="true">'
        f"{inner}</svg>"
    )


def get_dashboard_inline_icons() -> Dict[str, str]:
    """Provide compact inline SVG strings consumed by dynamic console renderers."""
    return {
        "map_pin": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/>'
            '<circle cx="12" cy="10" r="3"/></svg>'
        ),
        "qr_code": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<rect width="5" height="5" x="3" y="3" rx="1"/><rect width="5" height="5" x="16" y="3" rx="1"/>'
            '<rect width="5" height="5" x="3" y="16" rx="1"/><path d="M21 16h-3a2 2 0 0 0-2 2v3"/>'
            '<path d="M21 21v.01"/><path d="M12 7v3a2 2 0 0 1-2 2H7"/><path d="M3 12h.01"/>'
            '<path d="M12 3h.01"/><path d="M12 16v.01"/><path d="M16 12h1"/><path d="M21 12v.01"/>'
            '<path d="M12 21v-1"/></svg>'
        ),
        "signal": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<path d="M2 20h.01"/><path d="M7 20v-4"/><path d="M12 20v-8"/>'
            '<path d="M17 20V8"/><path d="M22 4v16"/></svg>'
        ),
        "clock": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>'
        ),
        "trash": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>'
            '<path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/></svg>'
        ),
        "navigation": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<polygon points="3 11 22 2 13 21 11 13 3 11"/></svg>'
        ),
        "cpu": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<rect width="16" height="16" x="4" y="4" rx="2"/><rect width="6" height="6" x="9" y="9" rx="1"/>'
            '<path d="M15 2v2"/><path d="M15 20v2"/><path d="M2 15h2"/><path d="M2 9h2"/>'
            '<path d="M20 15h2"/><path d="M20 9h2"/><path d="M9 2v2"/><path d="M9 20v2"/></svg>'
        ),
        "external": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<path d="M15 3h6v6"/><path d="M10 14 21 3"/>'
            '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>'
        ),
        "wifi": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<path d="M12 20h.01"/><path d="M2 8.82a15 15 0 0 1 20 0"/>'
            '<path d="M5 12.859a10 10 0 0 1 14 0"/><path d="M8.5 16.429a5 5 0 0 1 7 0"/></svg>'
        ),
        "layers": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/>'
            '<path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/>'
            '<path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/></svg>'
        ),
        "edit": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<path d="M12 20h9"/><path d="M16.376 3.622a1 1 0 0 1 3.002 3.002L7.368 18.635a2 2 0 0 1-.855.506l-2.872.838a.5.5 0 0 1-.62-.62l.838-2.872a2 2 0 0 1 .506-.854z"/></svg>'
        ),
        "chevron_down": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="w-4 h-4 shrink-0" aria-hidden="true">'
            '<path d="m6 9 6 6 6-6"/></svg>'
        ),
        "locate": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
            'class="shrink-0" aria-hidden="true">'
            '<line x1="2" x2="5" y1="12" y2="12"/><line x1="19" x2="22" y1="12" y2="12"/>'
            '<line x1="12" x2="12" y1="2" y2="5"/><line x1="12" x2="12" y1="19" y2="22"/>'
            '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="3"/></svg>'
        ),
    }


def build_console_header_section(
    *,
    role: str,
    full_name: str,
    is_admin: bool,
) -> Node:
    """Build the Operations Console top header card with role badge, controls, and tabs."""
    tabs = ADMIN_TABS if is_admin else JANITOR_TABS
    tab_buttons: List[Node] = []

    for tab_id, label_txt, icon_kind in tabs:
        badge_el = (
            span(
                "0",
                id="tab-priority-badge",
                class_="hidden ml-0.5 rounded-full px-1.5 text-[10px] font-bold font-mono bg-[#FFF0EE] text-[#C84F49] border border-[#FAD6D2]",
            )
            if tab_id == "priority"
            else None
        )
        tab_buttons.append(
            button(
                _tab_svg(icon_kind, 14),
                span(label_txt),
                badge_el,
                type="button",
                role="tab",
                data_dash_tab=tab_id,
                aria_selected="true" if tab_id == "overview" else "false",
                class_=(
                    "inline-flex items-center gap-1.5 rounded-full min-h-[38px] px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap shrink-0 "
                    + (
                        "bg-[#14532D] text-white shadow-sm"
                        if tab_id == "overview"
                        else "bg-transparent text-[#55655C] hover:bg-[#F2F6F2] hover:text-[#14532D]"
                    )
                ),
            )
        )

    role_badge_cls = (
        "bg-[#E9F4EC] text-[#14532D] border-[#CBE4D3]"
        if is_admin
        else "bg-[#FFF6E4] text-[#9A6310] border-[#FDE8BF]"
    )

    return section(
        div(
            div(
                div(
                    h1(
                        "Operations Console",
                        class_="font-jakarta text-xl sm:text-2xl font-extrabold tracking-tight text-[#14231B]",
                    ),
                    span(
                        role,
                        class_=f"inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider border {role_badge_cls}",
                    ),
                    span(
                        id="dash-work-area-pill",
                        class_="hidden inline-flex items-center rounded-full bg-[#FFF6E4] border border-[#FDE8BF] px-2.5 py-0.5 text-[11px] font-semibold text-[#9A6310]",
                    ),
                    class_="flex flex-wrap items-center gap-2.5",
                ),
                p(
                    span("Welcome back, ", strong(full_name, class_="text-[#1A2620]")),
                    span(" · ", class_="text-[#D4DDD6]"),
                    span("Syncing live telemetry...", id="dash-sync-time", class_="font-mono text-[11px]"),
                    class_="text-xs text-[#617067] m-0",
                ),
                class_="space-y-1.5 min-w-0",
            ),
            div(
                div(
                    select(
                        option("All Stations (0)" if is_admin else "My Work Area (0)", value="all"),
                        id="dash-station-filter",
                        aria_label="Filter by station",
                        class_="ss-select appearance-none w-full h-10 pl-4 pr-10 rounded-full border border-[#DCE5DC] bg-[#F8F9F6] hover:bg-white text-xs font-semibold text-[#1A2620] focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] truncate cursor-pointer transition-colors",
                    ),
                    icons.chevron_down(
                        15,
                        "pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-[#5E6D64] w-4 h-4",
                    ),
                    class_="relative flex-1 sm:flex-none sm:w-64 lg:w-72 max-w-full min-w-0",
                ),
                button(
                    span(icons.refresh_cw(14), id="dash-refresh-icon", class_="inline-flex"),
                    span("Refresh", class_="hidden sm:inline"),
                    id="dash-refresh-btn",
                    type="button",
                    aria_label="Refresh telemetry",
                    class_="inline-flex items-center justify-center gap-1.5 h-10 w-10 sm:w-auto sm:px-4 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-xs font-semibold text-[#14532D] transition-colors shrink-0",
                ),
                class_="flex flex-nowrap items-center gap-2 w-full lg:w-auto lg:shrink-0 min-w-0",
            ),
            class_="flex flex-col lg:flex-row lg:items-center justify-between gap-3.5 lg:gap-4",
        ),
        div(
            *tab_buttons,
            role="tablist",
            aria_label="Operations Console sections",
            class_="mobile-h-scroll flex flex-nowrap md:flex-wrap items-center justify-start gap-2 pt-3 pb-1 -mx-1 px-1 border-t border-[#EFF3EE] overflow-x-auto scrollbar-none",
        ),
        class_="w-full min-w-0 max-w-full overflow-hidden bg-white rounded-2xl border border-[#E5EAE4] px-3.5 sm:px-5 py-3.5 sm:py-4 shadow-[0_1px_3px_rgba(20,83,45,0.03)] space-y-3.5 sm:space-y-4",
    )


def render_dashboard_access_denied_page(
    *,
    reason: str,
    current_user: Optional[Dict[str, Any]] = None,
) -> str:
    """Render the Access Denied screen for inactive or non-staff authenticated accounts."""
    content = main_el(
        div(
            div(
                icons.shield_alert(24),
                class_="w-12 h-12 rounded-full bg-[#FFF0EE] text-[#C84F49] flex items-center justify-center mx-auto",
            ),
            h2("Access Denied", class_="text-lg font-bold text-[#14231B] font-jakarta"),
            p(reason, class_="text-xs text-[#65736A] leading-relaxed"),
            form(
                input_el(type="hidden", name="next", value="/"),
                button(
                    icons.log_out(14),
                    span("Sign Out & Return Home"),
                    type="submit",
                    class_="px-4 py-2.5 text-xs font-semibold rounded-full bg-[#EFF2EF] text-[#14231B] hover:bg-[#E1E8E1] transition-colors inline-flex items-center gap-2",
                ),
                action="/ssr/auth/sign-out",
                method="post",
                class_="pt-2",
            ),
            class_="bg-white rounded-2xl border border-[#FADAD7] p-8 max-w-md w-full text-center space-y-4 shadow-sm",
        ),
        class_="flex-1 flex flex-col items-center justify-center p-6",
    )
    return render_page_shell(
        page_title="Access Denied — SortSense Operations Console",
        description="Staff role verification required.",
        active_path="/dashboard",
        content=content,
        current_user=current_user,
    )
