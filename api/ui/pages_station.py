"""
Python SSR + HTMX Renderer for /stations/{station_id} (Live Station Detail).

Loads live station telemetry server-side via api/db.py and api/services/locator.py,
renders the compact station header, interactive Leaflet mini-map, hierarchical
Floor • Disposal Area compartment grid, and HTMX 5-second auto-refresh fragment.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from api.services.categories import CATEGORY_COLORS, STATUS_LABELS
from api.services.locator import build_google_maps_directions_url
from api.ui import icons
from api.ui.html import (
    Node,
    a,
    article,
    aside,
    button,
    div,
    h1,
    h2,
    h3,
    li,
    main_el,
    p,
    section,
    span,
    strong,
    ul,
)
from api.ui.layout import render_page_shell


def _render_status_pill(status: str, has_sensor_error: bool) -> Node:
    if has_sensor_error:
        return span(
            icons.alert_triangle(11),
            "Sensor Error",
            class_="inline-flex items-center gap-1 rounded-full bg-[#FFEDE5] border border-[#FDCBB9] px-2 py-0.5 text-[11px] font-semibold text-[#9A3412] whitespace-nowrap shrink-0",
        )
    if status == "available":
        return span(
            icons.check_circle(11),
            STATUS_LABELS["available"],
            class_="inline-flex items-center gap-1 rounded-full bg-[#E6F4EC] border border-[#CBE4D3] px-2 py-0.5 text-[11px] font-semibold text-[#14532D] whitespace-nowrap shrink-0",
        )
    if status == "nearly-full":
        return span(
            icons.alert_triangle(11),
            STATUS_LABELS["nearly-full"],
            class_="inline-flex items-center gap-1 rounded-full bg-[#FFF6E4] border border-[#FDE8BF] px-2 py-0.5 text-[11px] font-semibold text-[#9A6310] whitespace-nowrap shrink-0",
        )
    if status == "full":
        return span(
            icons.circle_x(11),
            STATUS_LABELS["full"],
            class_="inline-flex items-center gap-1 rounded-full bg-[#FFF0EE] border border-[#FAD6D2] px-2 py-0.5 text-[11px] font-semibold text-[#B43D38] whitespace-nowrap shrink-0",
        )
    return span(
        icons.circle_help(11),
        "Unavailable",
        class_="inline-flex items-center gap-1 rounded-full bg-[#EFF2EF] border border-[#DCE3DC] px-2 py-0.5 text-[11px] font-semibold text-[#606E66] whitespace-nowrap shrink-0",
    )


def _render_compact_bin_card(bin_item: Dict[str, Any]) -> Node:
    op_status = str(bin_item.get("operational_status") or "").upper()
    has_sensor_error = op_status == "SENSOR_ERROR"
    raw_fill = bin_item.get("fill")
    is_valid_fill = (
        isinstance(raw_fill, (int, float))
        and not isinstance(raw_fill, bool)
        and math.isfinite(raw_fill)
    )
    is_offline = has_sensor_error or not is_valid_fill
    fill_num = 0.0 if is_offline else max(0.0, min(100.0, float(raw_fill)))

    if has_sensor_error:
        bar_color = "#9A3412"
        pct_cls = "text-[#9A3412]"
    elif is_offline:
        bar_color = "#CBD5E1"
        pct_cls = "text-[#65736A]"
    elif fill_num >= 80:
        bar_color = "#DC4C46"
        pct_cls = "text-[#B93832]"
    elif fill_num >= 50:
        bar_color = "#D98A1C"
        pct_cls = "text-[#9A6310]"
    else:
        bar_color = "#14532D"
        pct_cls = "text-[#14532D]"

    updated = str(bin_item.get("updated") or "No reading")
    if has_sensor_error:
        ts_line = "Sensor error · reading unavailable"
    elif bin_item.get("status") == "unknown":
        prefix = "No reading" if updated == "No reading" else f"Last report {updated}"
        ts_line = f"{prefix} · offline"
    else:
        ts_line = f"Updated {updated}"

    pct_label = "N/A" if has_sensor_error else ("—" if raw_fill is None else f"{int(round(fill_num))}%")
    cat_slug = str(bin_item.get("category") or "general")
    dot_color = CATEGORY_COLORS.get(cat_slug, "#65736A")

    sim_badge = (
        span(
            "Simulated",
            class_="mt-0.5 inline-flex items-center rounded-full bg-amber-100 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-amber-800",
        )
        if bin_item.get("reading_source") == "SIMULATED"
        else None
    )

    accepts = bin_item.get("accepts") or []
    accepts_block = (
        div(
            span(
                "Accepted",
                class_="block text-[10px] font-bold uppercase tracking-wider text-[#5A6B61]",
            ),
            ul(
                *[
                    li(
                        icons.check(12, "text-[#16A34A] shrink-0"),
                        span(item, class_="truncate"),
                        class_="flex items-center gap-1.5",
                    )
                    for item in accepts
                ],
                class_="text-xs space-y-1 text-[#425249]",
            ),
            class_="space-y-1",
        )
        if accepts
        else None
    )

    return article(
        div(
            div(
                div(
                    span(
                        class_="h-2.5 w-2.5 rounded-full shrink-0",
                        style=f"background-color: {dot_color}",
                    ),
                    div(
                        h3(
                            bin_item.get("label") or "Waste bin",
                            class_="font-jakarta text-sm font-semibold text-[#14231B] leading-snug truncate",
                        ),
                        sim_badge,
                        class_="min-w-0",
                    ),
                    class_="flex items-center gap-2 min-w-0",
                ),
                _render_status_pill(str(bin_item.get("status") or "unknown"), has_sensor_error),
                class_="flex items-start justify-between gap-2",
            ),
            div(
                div(
                    span("Fill level", class_="text-[11px] font-medium text-[#65736A]"),
                    strong(
                        pct_label,
                        class_=f"font-jakarta text-lg font-bold tabular-nums leading-none {pct_cls}",
                    ),
                    class_="flex items-baseline justify-between gap-2",
                ),
                div(
                    div(
                        class_="h-full rounded-full transition-all duration-300",
                        style=f"width: {fill_num:.0f}%; background-color: {bar_color}",
                    )
                    if not is_offline
                    else None,
                    class_="h-1.5 w-full rounded-full bg-slate-200/80 overflow-hidden",
                ),
                p(ts_line, title=ts_line, class_="text-[11px] text-[#65736A] truncate"),
                class_="p-2.5 rounded-lg bg-slate-50/80 border border-slate-100 space-y-1.5",
            ),
            accepts_block,
            class_="space-y-3",
        ),
        div(
            a(
                span("Category guide"),
                icons.arrow_right(12),
                href=f"/sorting-guide?category={cat_slug}",
                class_="inline-flex items-center gap-1 text-xs font-medium text-emerald-800 hover:text-[#0F3F22] transition-colors",
            ),
            class_="pt-2 border-t border-[#EDF1ED]",
        ),
        class_="bg-white rounded-xl border border-[#DCE5DC] p-3.5 flex flex-col justify-between gap-3 shadow-[0_1px_2px_rgba(20,83,45,0.03)] hover:border-[#A9C9B6] transition-colors",
    )


def render_station_compartments_fragment(
    station: Dict[str, Any],
    refreshed_at: Optional[str] = None,
) -> Node:
    """Render the HTMX auto-refreshing compartment grid section for a station."""
    sid_enc = quote(str(station["station_id"]), safe="")
    fetched_label = refreshed_at or datetime.now(timezone.utc).strftime("%H:%M:%S UTC")

    floors = station.get("floors") or []
    bins = station.get("bins") or []

    if floors:
        floor_nodes: List[Node] = []
        for fl in floors:
            areas = fl.get("areas") or []
            if not areas:
                floor_nodes.append(
                    div(
                        strong(fl["name"], class_="text-[#14231B]"),
                        " — No active disposal areas configured on this floor.",
                        class_="rounded-xl bg-white border border-[#E1E8E1] p-4 text-xs text-[#65736A]",
                    )
                )
            else:
                for ar in areas:
                    ar_bins = ar.get("bins") or []
                    bin_count = len(ar_bins)
                    floor_nodes.append(
                        div(
                            div(
                                div(
                                    span(
                                        f"{fl['name']} • {ar['name']}",
                                        class_="inline-flex items-center rounded-md bg-[#EBF4EE] px-2 py-0.5 text-xs font-medium text-[#14532D]",
                                    ),
                                    span(ar["description"], class_="text-xs text-[#65736A]")
                                    if ar.get("description")
                                    else None,
                                    class_="flex flex-wrap items-center gap-2",
                                ),
                                span(
                                    f"{bin_count} {'bin' if bin_count == 1 else 'bins'}",
                                    class_="text-[11px] font-medium text-[#65736A]",
                                ),
                                class_="flex flex-wrap items-center justify-between gap-2 pb-1.5 border-b border-[#E2EAE2]",
                            ),
                            (
                                div(
                                    *[_render_compact_bin_card(b) for b in ar_bins],
                                    class_="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5",
                                )
                                if ar_bins
                                else p(
                                    "No active bins configured in this area.",
                                    class_="text-xs text-[#65736A]",
                                )
                            ),
                            class_="space-y-3",
                        )
                    )
        body_block: Node = div(*floor_nodes, class_="space-y-5")
    elif not bins:
        body_block = div(
            h3("No bins configured", class_="font-jakarta text-sm font-bold text-[#14231B]"),
            p(
                "This station does not currently have active bins assigned.",
                class_="text-xs text-[#65736A]",
            ),
            class_="bg-white rounded-2xl border border-[#DCE5DC] p-8 text-center space-y-1.5",
        )
    else:
        body_block = div(
            *[_render_compact_bin_card(b) for b in bins],
            class_="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5",
        )

    return section(
        div(
            div(
                h2(
                    "Bins at this station",
                    class_="font-jakarta text-lg sm:text-xl font-bold text-[#14231B]",
                ),
                p(
                    "Live compartment telemetry auto-refreshes every 5 seconds; offline or stale sensors are marked unavailable.",
                    class_="text-xs text-[#617067]",
                ),
            ),
            span(
                icons.clock(13, "text-[#14532D]"),
                span(f"Updated {fetched_label}"),
                class_="inline-flex items-center gap-1.5 rounded-full bg-white border border-[#DCE5DC] px-3 py-1 text-xs font-medium text-[#55655C]",
            ),
            class_="flex flex-wrap items-center justify-between gap-2",
        ),
        body_block,
        id="station-compartments-live",
        hx_get=f"/ssr/stations/{sid_enc}/compartments",
        hx_trigger="every 5s",
        hx_swap="outerHTML",
        class_="space-y-4",
    )


def _build_leaflet_init_js(station: Dict[str, Any]) -> Optional[str]:
    coords = station.get("coordinates")
    if not coords or len(coords) != 2:
        return None
    lat, lng = float(coords[0]), float(coords[1])
    name_json = json.dumps(station.get("name") or station.get("station_id") or "Station")
    color = "#176B45"
    status_color = station.get("status_color")
    if status_color == "red":
        color = "#C84F49"
    elif status_color == "yellow":
        color = "#C48419"

    return f"""
(function() {{
  if (typeof L === 'undefined') return;
  var el = document.getElementById('station-mini-map');
  if (!el) return;
  var map = L.map(el, {{ zoomControl: false, attributionControl: false }}).setView([{lat}, {lng}], 17);
  L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{ maxZoom: 19 }}).addTo(map);
  var pinHtml = '<svg width="34" height="42" viewBox="0 0 36 44" fill="none" xmlns="http://www.w3.org/2000/svg">'
    + '<path d="M18 2C9.72 2 3 8.72 3 17C3 27.63 18 41.5 18 41.5C18 41.5 33 27.63 33 17C33 8.72 26.28 2 18 2Z" fill="{color}" stroke="#FFFFFF" stroke-width="2.5"/>'
    + '<circle cx="18" cy="16.5" r="5.5" fill="#FFFFFF"/>'
    + '<circle cx="18" cy="16.5" r="2.4" fill="{color}"/>'
    + '</svg>';
  var icon = L.divIcon({{ html: pinHtml, className: '', iconSize: [34, 42], iconAnchor: [17, 42] }});
  L.marker([{lat}, {lng}], {{ icon: icon }}).addTo(map).bindTooltip({name_json});
}})();
"""


def render_station_detail_page(
    station_id: str,
    station: Optional[Dict[str, Any]] = None,
    error_message: Optional[str] = None,
    current_user: Optional[Dict[str, Any]] = None,
) -> str:
    """Render the full /stations/{station_id} page (live, not-found, or offline error)."""
    back_link = a(
        icons.arrow_left(14),
        span("Back to all stations"),
        href="/find-bin",
        class_="inline-flex items-center gap-1.5 text-xs font-semibold text-[#14532D] hover:text-[#0F3F22] mb-2 transition-colors",
    )

    if error_message:
        body_nodes = [
            back_link,
            div(
                icons.alert_circle(26, "text-[#C84F49] mx-auto"),
                h2(
                    "Telemetry service unavailable",
                    class_="font-jakarta text-base font-bold text-[#14231B]",
                ),
                p(error_message, class_="text-xs text-[#65736A]"),
                a(
                    icons.refresh_cw(13),
                    "Retry connection",
                    href=f"/stations/{quote(station_id, safe='')}",
                    class_="mt-2 inline-flex items-center gap-1.5 h-9 px-4 rounded-full bg-[#14532D] text-white text-xs font-semibold hover:bg-[#0F3F22] transition-colors",
                ),
                class_="bg-white rounded-2xl border border-[#FADAD7] p-8 text-center space-y-2.5 max-w-md mx-auto my-8",
            ),
        ]
        return render_page_shell(
            page_title="Telemetry Unavailable — SortSense",
            description="SortSense station telemetry status page.",
            active_path="/find-bin",
            content=main_el(*body_nodes, class_="flex-1 w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-12 py-5 space-y-5 overflow-x-clip"),
            current_user=current_user,
        )

    if station is None:
        body_nodes = [
            back_link,
            div(
                icons.map_pin_off(26, "text-[#8B9A91] mx-auto"),
                h2("Station not found", class_="font-jakarta text-base font-bold text-[#14231B]"),
                p(
                    f'No active station matched identifier "{station_id}".',
                    class_="text-xs text-[#65736A]",
                ),
                a(
                    "Return to locator",
                    href="/find-bin",
                    class_="mt-2 inline-flex items-center justify-center h-9 px-4 rounded-full bg-[#14532D] text-white text-xs font-semibold hover:bg-[#0F3F22] transition-colors",
                ),
                class_="bg-white rounded-2xl border border-[#DCE5DC] p-8 text-center space-y-2.5 max-w-md mx-auto my-8",
            ),
        ]
        return render_page_shell(
            page_title="Station Not Found — SortSense",
            description="SortSense campus recycling station lookup.",
            active_path="/find-bin",
            content=main_el(*body_nodes, class_="flex-1 w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-12 py-5 space-y-5 overflow-x-clip"),
            current_user=current_user,
        )

    coords = station.get("coordinates")
    has_coords = bool(station.get("has_valid_coordinates") and coords)
    sid_enc = quote(str(station["station_id"]), safe="")
    directions_url = station.get("directions_url") or build_google_maps_directions_url(
        latitude=coords[0] if has_coords and coords else None,
        longitude=coords[1] if has_coords and coords else None,
        address=station.get("landmark"),
        name=station.get("name"),
        destination_place_id=(
            station.get("destination_place_id")
            or station.get("google_place_id")
            or station.get("place_id")
        ),
    )

    directions_btn = (
        a(
            icons.navigation(13),
            span("Get Directions"),
            href=directions_url,
            target="_blank",
            rel="noopener noreferrer",
            class_="inline-flex items-center justify-center gap-1.5 h-10 px-4 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold transition-colors shadow-xs",
        )
        if directions_url
        else button(
            icons.navigation(13),
            span("Directions unavailable"),
            type="button",
            disabled=True,
            title="Directions unavailable",
            class_="inline-flex items-center justify-center gap-1.5 h-10 px-4 rounded-full border border-[#DCE5DC] bg-[#F5F7F5] text-xs font-semibold text-[#8A9890] cursor-not-allowed",
        )
    )

    refresh_btn = button(
        icons.refresh_cw(13),
        span("Refresh status"),
        type="button",
        hx_get=f"/ssr/stations/{sid_enc}/compartments",
        hx_target="#station-compartments-live",
        hx_swap="outerHTML",
        class_="inline-flex items-center justify-center gap-1.5 h-10 px-4 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-[#14532D] text-xs font-semibold transition-colors",
    )

    mini_map = (
        div(id="station-mini-map", class_="h-full w-full")
        if has_coords
        else div(
            icons.map_pin_off(20, "text-[#C48419]"),
            strong("Location not calibrated", class_="font-semibold text-[#1A2620]"),
            span("GPS coordinates have not been registered yet.", class_="text-[11px]"),
            class_="h-full w-full flex flex-col items-center justify-center bg-[#F7F8F4] text-[#65736A] text-xs gap-1.5 p-4 text-center",
        )
    )

    meta_children: List[Any] = []
    if station.get("description"):
        meta_children.append(span(station["description"]))
        meta_children.append(span("•", class_="text-slate-300"))
    if has_coords:
        meta_children.append(
            span(
                icons.map_pin(12, "text-[#14532D]"),
                f"{coords[0]:.4f}, {coords[1]:.4f}",
                class_="inline-flex items-center gap-1 font-mono text-[11px]",
            )
        )
    else:
        meta_children.append(
            span("Location not calibrated", class_="text-[#B47010] font-medium")
        )

    hero_card = section(
        div(
            div(
                span(
                    span(class_="h-1.5 w-1.5 rounded-full bg-[#16A34A]"),
                    f"Station {station['station_id']} · Live telemetry",
                    class_="inline-flex items-center gap-1.5 rounded-full bg-[#EAF4ED] border border-[#D1E6D7] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#14532D]",
                ),
                span(
                    f"{station['available_bins']} of {station['total_bins']} bins available",
                    class_="inline-flex items-center rounded-full bg-[#F3F6F3] border border-[#E2E8E2] px-2.5 py-0.5 text-[11px] font-semibold text-[#47574E]",
                ),
                class_="flex flex-wrap items-center gap-2",
            ),
            div(
                h1(
                    station["name"],
                    span(f" — {station['landmark']}", class_="text-[#14532D]")
                    if station.get("landmark")
                    else None,
                    class_="font-jakarta text-xl sm:text-2xl font-bold leading-snug tracking-tight text-[#14231B]",
                ),
                div(
                    *meta_children,
                    class_="text-xs text-slate-500 mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1",
                ),
            ),
            div(directions_btn, refresh_btn, class_="flex flex-wrap items-center gap-2 pt-0.5"),
            class_="flex-1 min-w-0 space-y-2.5",
        ),
        div(
            mini_map,
            class_="relative h-[170px] sm:h-[185px] w-full lg:w-[320px] shrink-0 rounded-xl overflow-hidden border border-[#DCE5DC] bg-[#E5EAE5]",
        ),
        class_="bg-white rounded-2xl border border-[#DCE5DC] p-4 sm:p-5 shadow-[0_1px_3px_rgba(20,83,45,0.03)] flex flex-col lg:flex-row lg:items-center justify-between gap-4",
    )

    notice = aside(
        icons.info_icon(16, "text-[#14532D] shrink-0 mt-0.5"),
        p(
            strong("Live station telemetry: ", class_="font-semibold text-[#14231B]"),
            "Fill percentages and online status are reported directly by the SortSense Cloud API. "
            "Always confirm physical compartment labels before disposal.",
            class_="leading-relaxed",
        ),
        class_="rounded-xl bg-[#EDF4EF] border border-[#DCE8E0] px-4 py-3 flex items-start gap-2.5 text-xs text-[#4C6156]",
    )

    content = main_el(
        back_link,
        hero_card,
        render_station_compartments_fragment(station),
        notice,
        class_="flex-1 w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-12 py-5 space-y-5 overflow-x-clip",
    )

    return render_page_shell(
        page_title=f"{station['name']} — Live Station Telemetry | SortSense",
        description=f"Live compartment fill levels and sorting guidance for {station['name']} ({station['station_id']}).",
        active_path="/find-bin",
        content=content,
        current_user=current_user,
        include_leaflet=has_coords,
        body_class="min-h-screen w-full flex flex-col bg-[#F8F9F6] text-[#202A25] overflow-x-clip",
        extra_scripts=_build_leaflet_init_js(station),
    )

