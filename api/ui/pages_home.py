"""
Python SSR + HTMX Renderer for / (SortSense Campus Landing Page).

Renders all 6 editorial sections of the SortSense homepage with live
database-backed station preview and mission counters, plus HTMX-powered
interactive 3-step hardware walkthrough and 4-stream category showcase.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from api.services.categories import (
    CATEGORY_CATALOG,
    CATEGORY_COLORS,
    STANDARD_CATEGORY_SLUGS,
    get_category_by_slug,
    list_categories,
)
from api.services.locator import has_valid_coordinates, is_test_station, normalize_station_for_locator
from api.ui import icons
from api.ui.html import (
    Node,
    a,
    br,
    button,
    div,
    h1,
    h2,
    h3,
    h4,
    i_el,
    img,
    main_el,
    p,
    raw,
    section,
    small,
    span,
    strong,
)
from api.ui.layout import render_page_shell

LOCAL_CAMPUS_PLACEHOLDER = "/images/campus-station-placeholder.svg"
BINS_STORY_PHOTO = (
    "https://images.unsplash.com/photo-1532996122724-e3c354a0b15b"
    "?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&q=85&w=1200"
)

WALKTHROUGH_STEPS: List[Dict[str, str]] = [
    {
        "id": "scan",
        "step_number": "01",
        "label": "Step 01 / Scan",
        "title": "Show the item",
        "summary": "Hold an item in front of the dedicated camera scanning area beside the bins.",
        "highlight": "Separate camera scanning zone beside bins",
    },
    {
        "id": "guide",
        "step_number": "02",
        "label": "Step 02 / Sort",
        "title": "Follow the light",
        "summary": "The matching category LED indicator lights up directly above the correct bin aperture.",
        "highlight": "Illuminated wall-mounted LED above matching bin",
    },
    {
        "id": "locate",
        "step_number": "03",
        "label": "Step 03 / Locate",
        "title": "Find a station",
        "summary": "Check nearby campus stations and live compartment availability before you walk.",
        "highlight": "Live bin availability & station preview",
    },
]


def _two_digits(value: int) -> str:
    return f"0{value}" if value < 10 else str(value)


def pick_primary_campus_station(stations: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Prefer calibrated, non-test, online campus stations for the hero spotlight."""
    if not stations:
        return None

    def rank(st: Dict[str, Any]):
        sid = str(st.get("station_id") or "")
        name = str(st.get("name") or "")
        cal = has_valid_coordinates(st.get("latitude"), st.get("longitude"))
        return (
            1 if is_test_station(sid, name) else 0,
            0 if cal else 1,
            0 if st.get("is_online") else 1,
            0 if st.get("image_url") else 1,
            name.lower(),
        )

    return sorted(stations, key=rank)[0]


def _step_icon(step_id: str, size: int = 18) -> Any:
    if step_id == "scan":
        return icons.scan_line(size)
    if step_id == "guide":
        return icons.lightbulb(size)
    return icons.locate_fixed(size)


def _render_walkthrough_stage_body(
    step_id: str,
    primary_raw: Optional[Dict[str, Any]],
    primary_norm: Optional[Dict[str, Any]],
) -> Node:
    if step_id == "scan":
        return div(
            div(
                div(
                    div(
                        icons.camera(16),
                        class_="w-8 h-8 rounded-full bg-[#223F30] grid place-items-center text-[#D8ED8F] border border-[#D8ED8F]/40 shrink-0",
                    ),
                    span("AI Vision Scanner · Side Booth", class_="text-xs font-bold text-[#D0E4D7] flex-1 truncate"),
                    span(
                        "ACTIVE",
                        class_="text-[9px] font-extrabold uppercase tracking-wider px-2 py-1 rounded-md bg-[#48A868]/20 text-[#D8ED8F] border border-[#48A868]/35 shrink-0",
                    ),
                    class_="flex items-center gap-3 mb-3.5 pb-3 border-b border-white/10",
                ),
                div(
                    div(
                        span(class_="w-4 h-4 absolute top-3 left-3 border-t-2 border-l-2 border-[#D8ED8F]"),
                        span(class_="w-4 h-4 absolute top-3 right-3 border-t-2 border-r-2 border-[#D8ED8F]"),
                        span(class_="w-4 h-4 absolute bottom-3 left-3 border-b-2 border-l-2 border-[#D8ED8F]"),
                        span(class_="w-4 h-4 absolute bottom-3 right-3 border-b-2 border-r-2 border-[#D8ED8F]"),
                        div(class_="scan-laser-line"),
                        div(
                            div(
                                div(class_="w-5 h-3.5 absolute -top-3 left-2.5 bg-[#38A6A0] rounded-t border border-white/70"),
                                div(
                                    span(
                                        "PET",
                                        class_="text-[10px] font-extrabold text-white bg-[#0F4C35]/80 px-1.5 py-0.5 rounded",
                                    ),
                                    class_="absolute inset-0 grid place-items-center",
                                ),
                                class_="w-11 h-24 rounded-xl border-2 border-white/80 relative shadow-lg -rotate-6",
                                style="background: linear-gradient(135deg, rgba(56,166,160,0.6), rgba(216,237,143,0.3))",
                            ),
                            class_="relative z-10",
                        ),
                        div(
                            strong(
                                icons.sparkles(13, "text-[#D8ED8F]"),
                                "Plastic Bottle",
                                class_="flex items-center gap-1.5 text-[11px] text-white",
                            ),
                            small("98% Confidence · Direct to Blue Bin", class_="text-[#B7D1C3] text-[9px]"),
                            class_="absolute bottom-3 right-3 bg-[#0F4C35]/95 border border-[#D8ED8F]/40 px-3 py-2 rounded-xl grid gap-0.5 shadow-lg",
                        ),
                        class_="w-full h-full relative flex items-center justify-center",
                    ),
                    class_="flex-1 min-h-[172px] relative flex items-center justify-center rounded-xl border border-dashed border-[#D8ED8F]/25",
                    style="background: radial-gradient(circle at center, rgba(30,65,48,0.6) 0%, rgba(13,29,21,0.95) 70%)",
                ),
                class_="flex-1 flex flex-col bg-[#13241B] rounded-2xl p-4 sm:p-5 text-white border border-[#233E30]",
            ),
            div(
                strong("Separate Optical Scanning Console", class_="block text-xs text-[#176B45] mb-1"),
                p(
                    "Hold the item briefly in the camera area beside the bins. Instant vision inference classifies it before disposal.",
                    class_="text-[11px] text-[#65736A] leading-relaxed m-0",
                ),
                class_="shrink-0 px-4 py-3.5 bg-[#F6F8F6] rounded-xl border border-[#E1E8E1]",
            ),
            class_="flex-1 min-h-0 flex flex-col justify-between gap-4 animate-fade-in",
        )

    if step_id == "guide":
        led_specs = [
            ("Plastic", "MATCHED", True, "Available", "bg-[#E6F3EB] text-[#176B45]", "#38A6A0"),
            ("Paper", "Standby", False, "Available", "bg-[#E6F3EB] text-[#176B45]", "#D49A3A"),
            ("Metal", "Standby", False, "Nearly Full", "bg-[#FFF6E4] text-[#94600D]", "#71849A"),
            ("General", "Standby", False, "Available", "bg-[#E6F3EB] text-[#176B45]", "#776F68"),
        ]
        led_cards: List[Node] = []
        bin_cards: List[Node] = []
        for label_name, state_txt, is_lit, fill_txt, fill_cls, lid_hex in led_specs:
            led_cards.append(
                div(
                    div(
                        div(class_="lamp-glow") if is_lit else None,
                        icons.lightbulb(14) if is_lit else None,
                        class_=(
                            "w-7 h-7 rounded-full grid place-items-center relative "
                            + (
                                "bg-[#38A6A0] text-white shadow-[0_0_14px_#38A6A0]"
                                if is_lit
                                else "bg-[#E0E6E2] border border-[#CFD8D2]"
                            )
                        ),
                    ),
                    span(label_name, class_="text-[11px] font-bold text-[#202A25]"),
                    span(
                        state_txt,
                        class_="text-[9px] font-extrabold uppercase "
                        + ("text-[#38A6A0]" if is_lit else "text-[#65736A]"),
                    ),
                    class_=(
                        "flex flex-col items-center text-center gap-1 p-2 rounded-xl border "
                        + (
                            "border-[#38A6A0] bg-[#F0FAF8] shadow-[0_0_16px_rgba(56,166,160,0.22)]"
                            if is_lit
                            else "border-[#E1E8E1] bg-white"
                        )
                    ),
                )
            )
            bin_cards.append(
                div(
                    div(class_="h-2.5 rounded mb-2.5", style=f"background-color: {lid_hex}"),
                    strong(label_name, class_="block text-xs text-[#202A25] mb-1.5"),
                    span(fill_txt, class_=f"inline-block text-[9px] font-bold px-1.5 py-0.5 rounded-md {fill_cls}"),
                    class_=(
                        "rounded-xl p-3 text-center border "
                        + (
                            "border-[#38A6A0] bg-[#F2F9F8] shadow-sm"
                            if is_lit
                            else "border-[#E1E8E1] bg-[#F8FAF8]"
                        )
                    ),
                )
            )

        return div(
            div(
                span(
                    "Wall-Mounted Indicator Cues",
                    class_="block text-[10px] font-extrabold uppercase tracking-wider text-[#176B45] mb-2.5",
                ),
                div(*led_cards, class_="grid grid-cols-2 sm:grid-cols-4 gap-2.5"),
                class_="bg-[#EDF4EF] border border-[#D5E5DB] rounded-2xl p-3.5",
            ),
            div(*bin_cards, class_="grid grid-cols-2 sm:grid-cols-4 gap-2.5"),
            div(
                strong("Simple Physical Cueing", class_="block text-xs text-[#176B45] mb-1"),
                p(
                    "No moving robotic parts. Four ordinary bins equipped with internal ToF fill sensors and wall-mounted LEDs for instant clarity.",
                    class_="text-[11px] text-[#65736A] leading-relaxed m-0",
                ),
                class_="shrink-0 px-4 py-3.5 bg-[#F6F8F6] rounded-xl border border-[#E1E8E1]",
            ),
            class_="flex-1 min-h-0 flex flex-col justify-between gap-4 animate-fade-in",
        )

    fill_levels = (primary_raw or {}).get("fill_levels") or {}
    station_name = (primary_raw or {}).get("name") or "Campus Station"
    station_landmark = (primary_norm or {}).get("landmark") or "NTHU Campus"
    avail = (primary_norm or {}).get("available_bins", 0)
    total = (primary_norm or {}).get("total_bins", 4)

    rows: List[Node] = []
    for slug in STANDARD_CATEGORY_SLUGS:
        val = fill_levels.get(slug)
        has_reading = isinstance(val, (int, float)) and not isinstance(val, bool)
        if not has_reading:
            bar_color = "#CBD5E1"
            badge_cls = "text-[#65736A]"
            badge_txt = "Offline / N/A"
            width_pct = 0
        elif float(val) >= 80:
            bar_color = "#C84F49"
            badge_cls = "text-[#C84F49]"
            badge_txt = f"Critical ({int(round(float(val)))}%)"
            width_pct = min(100, max(0, int(round(float(val)))))
        elif float(val) >= 50:
            bar_color = "#C48419"
            badge_cls = "text-[#C48419]"
            badge_txt = f"Filling ({int(round(float(val)))}%)"
            width_pct = min(100, max(0, int(round(float(val)))))
        else:
            bar_color = "#48A868"
            badge_cls = "text-[#176B45]"
            badge_txt = f"Available ({int(round(float(val)))}%)"
            width_pct = min(100, max(0, int(round(float(val)))))

        rows.append(
            div(
                div(class_="w-2 h-5 rounded", style=f"background-color: {CATEGORY_COLORS[slug]}"),
                span(slug.capitalize(), class_="font-bold text-[#202A25]"),
                div(
                    div(
                        class_="h-full rounded",
                        style=f"width: {width_pct}%; background-color: {bar_color}",
                    ),
                    class_="h-2 bg-[#E5EBE6] rounded overflow-hidden",
                ),
                span(badge_txt, class_=f"text-[10px] font-bold text-right {badge_cls}"),
                class_="grid grid-cols-[8px_52px_1fr_84px] sm:grid-cols-[8px_60px_1fr_98px] items-center gap-2 sm:gap-2.5 text-[11px]",
            )
        )

    return div(
        div(
            div(
                div(
                    icons.map_pin(18),
                    class_="w-11 h-11 rounded-xl bg-[#176B45] text-white grid place-items-center shrink-0",
                ),
                div(
                    span(
                        "LIVE STATION PREVIEW",
                        class_="block text-[10px] font-extrabold uppercase tracking-wider text-[#65736A]",
                    ),
                    h4(station_name, class_="font-jakarta text-base font-bold text-[#202A25] my-0.5 truncate"),
                    div(
                        span(icons.map_pin(12), station_landmark, class_="inline-flex items-center gap-1"),
                        span(
                            f"{avail}/{total} bins available",
                            class_="inline-flex items-center gap-1 font-semibold text-[#176B45]",
                        ),
                        class_="flex flex-wrap gap-3 text-[11px] text-[#53645A]",
                    ),
                    class_="min-w-0 flex-1",
                ),
                span(
                    "LIVE",
                    class_="px-2.5 py-1 rounded-md bg-[#E6F3EB] text-[#176B45] text-[10px] font-extrabold shrink-0",
                ),
                class_="flex items-start gap-3.5 pb-4 border-b border-[#E1E8E1]",
            ),
            div(*rows, class_="grid gap-3 my-auto py-3"),
            div(
                a(
                    span("Explore Campus Map"),
                    icons.arrow_right(14),
                    href="/find-bin",
                    class_="inline-flex items-center gap-1.5 h-9 px-4 rounded-xl bg-[#176B45] hover:bg-[#0F4C35] text-white text-xs font-bold transition-colors",
                ),
                small("Live campus station telemetry", class_="text-[#65736A] text-[11px]"),
                class_="flex flex-wrap items-center justify-between gap-2 pt-3.5 border-t border-[#E1E8E1]",
            ),
            class_="flex-1 flex flex-col justify-between bg-[#FBFCFB] border border-[#E1E8E1] rounded-2xl p-5",
        ),
        class_="flex-1 flex flex-col justify-between animate-fade-in",
    )


def render_home_walkthrough(
    active_step: str = "scan",
    primary_raw: Optional[Dict[str, Any]] = None,
    primary_norm: Optional[Dict[str, Any]] = None,
) -> Node:
    """Render the equalized 50/50 HTMX-swappable 3-step hardware walkthrough section."""
    valid_ids = [s["id"] for s in WALKTHROUGH_STEPS]
    step_id = active_step if active_step in valid_ids else "scan"
    current = next(s for s in WALKTHROUGH_STEPS if s["id"] == step_id)
    step_index = valid_ids.index(step_id) + 1

    tab_nodes: List[Node] = []
    for step in WALKTHROUGH_STEPS:
        is_active = step["id"] == step_id
        tab_nodes.append(
            a(
                div(
                    span(
                        step["step_number"],
                        class_="font-jakarta text-lg font-extrabold "
                        + ("text-[#14532D]" if is_active else "text-[#A4B4AB]"),
                    ),
                    div(
                        _step_icon(step["id"], 18),
                        class_="w-10 h-10 rounded-xl grid place-items-center transition-colors "
                        + (
                            "bg-[#14532D] text-white"
                            if is_active
                            else "bg-[#EEF5F1] text-[#14532D]"
                        ),
                    ),
                    class_="flex items-center gap-3 shrink-0",
                ),
                div(
                    span(
                        step["label"],
                        class_="block text-[10px] font-extrabold uppercase tracking-wider text-[#2E8A57] mb-0.5",
                    ),
                    h3(step["title"], class_="font-jakarta text-base font-bold text-[#14231B] leading-snug mb-1"),
                    p(step["summary"], class_="text-xs text-[#617067] leading-relaxed m-0"),
                    class_="flex-1 min-w-0",
                ),
                icons.chevron_right(
                    18,
                    "shrink-0 transition-transform "
                    + ("text-[#14532D] translate-x-0.5" if is_active else "text-[#A4B4AB]"),
                ),
                href=f"/?step={step['id']}#process",
                role="tab",
                id=f"tab-{step['id']}",
                aria_selected="true" if is_active else "false",
                aria_controls=f"panel-{step['id']}",
                hx_get=f"/ssr/home/walkthrough?step={step['id']}",
                hx_target="#home-walkthrough-shell",
                hx_swap="outerHTML",
                class_=(
                    "flex-1 flex items-center gap-3 sm:gap-4 w-full text-left rounded-2xl border px-4 py-4 sm:px-5 sm:py-5 bg-white transition-all "
                    + (
                        "border-[#14532D] shadow-[0_8px_24px_rgba(20,83,45,0.09)] ring-1 ring-[#14532D]/10"
                        if is_active
                        else "border-[#E1E8E1] hover:border-[#A9C9B6] hover:bg-[#FCFDFC]"
                    )
                ),
            )
        )

    stage_card = div(
        div(
            span(
                _step_icon(step_id, 13),
                current["highlight"],
                class_="inline-flex items-center gap-1.5 text-[11px] font-bold text-[#14532D] bg-[#EEF6F1] px-3 py-1.5 rounded-lg",
            ),
            span(f"Step {step_index} of 3", class_="text-[11px] font-bold text-[#65736A] shrink-0"),
            class_="flex flex-wrap items-center justify-between gap-2 pb-3.5 mb-4 border-b border-[#E8EFE9] shrink-0",
        ),
        _render_walkthrough_stage_body(step_id, primary_raw, primary_norm),
        role="tabpanel",
        id=f"panel-{step_id}",
        aria_labelledby=f"tab-{step_id}",
        class_="walkthrough-col h-full lg:h-[510px] w-full flex flex-col rounded-2xl border border-[#DCE5DC] bg-white p-5 sm:p-6 pb-6 sm:pb-7 shadow-[0_12px_32px_rgba(20,60,40,0.04)]",
    )

    return div(
        div(
            *tab_nodes,
            class_="walkthrough-col flex flex-col justify-between gap-4 h-full lg:h-[510px]",
            role="tablist",
            aria_label="SortSense workflow steps",
        ),
        stage_card,
        id="home-walkthrough-shell",
        class_="grid grid-cols-1 lg:grid-cols-2 items-stretch gap-6",
    )


def render_home_category_showcase(selected_slug: str = "plastic") -> Node:
    """Render the HTMX-swappable 'What are you holding?' 4-category showcase."""
    selected = get_category_by_slug(selected_slug) or CATEGORY_CATALOG[0]
    media = selected["media"]

    tab_buttons: List[Node] = []
    for idx, cat in enumerate(list_categories(), start=1):
        is_sel = cat["slug"] == selected["slug"]
        tab_buttons.append(
            a(
                span(
                    aria_hidden="true",
                    class_="absolute left-0 top-2 bottom-2 w-1 rounded-r-full "
                    + ("opacity-100" if is_sel else "opacity-0"),
                    style=f"background-color: {'#D8ED8F' if is_sel else cat['color']}",
                ),
                span(
                    f"0{idx}",
                    class_="font-mono text-xs font-bold "
                    + ("text-[#D8ED8F]" if is_sel else "text-[#8D9D93]"),
                ),
                span(
                    class_="h-2.5 w-2.5 rounded-full shrink-0"
                    + (" ring-2 ring-white/40" if is_sel else ""),
                    style=f"background-color: {cat['color']}",
                ),
                div(
                    strong(cat["name"], class_="block font-jakarta text-sm font-bold leading-snug"),
                    span(
                        cat["short_description"],
                        class_="block text-[11px] truncate "
                        + ("text-[#CBE0D4]" if is_sel else "text-[#6B7A71]"),
                    ),
                    class_="flex-1 min-w-0",
                ),
                icons.arrow_right(15, "shrink-0 " + ("text-white" if is_sel else "text-[#9AB0A2]")),
                href=f"/?cat={cat['slug']}#holding",
                role="tab",
                aria_selected="true" if is_sel else "false",
                hx_get=f"/ssr/home/category?cat={cat['slug']}",
                hx_target="#home-category-showcase",
                hx_swap="outerHTML",
                class_=(
                    "relative flex-1 flex items-center gap-3.5 py-3.5 px-5 text-sm text-left transition-colors "
                    + (
                        "bg-[#14532D] text-white"
                        if is_sel
                        else "bg-transparent text-[#1A2620] hover:bg-[#F1F6F2]"
                    )
                ),
            )
        )

    detail_panel = div(
        div(
            div(
                div(
                    div(
                        img(
                            src=media["image_url"],
                            alt=media["alt"],
                            loading="lazy",
                            class_="w-full h-full object-cover",
                        ),
                        div(
                            class_="absolute inset-0 bg-gradient-to-t from-black/30 via-transparent to-transparent pointer-events-none"
                        ),
                        span(
                            selected["name"],
                            class_="absolute top-2.5 left-2.5 rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white shadow-xs",
                            style=f"background-color: {selected['color']}",
                        ),
                        class_="relative h-44 sm:h-48 w-full rounded-xl overflow-hidden bg-[#E5EAE6]",
                    ),
                    div(
                        media["quick_tip"],
                        class_="rounded-xl bg-[#F7F9F7] border border-[#E8EFE9] px-3 py-2 text-[11px] font-semibold text-[#3C4F44] text-center",
                    ),
                    class_="rounded-2xl bg-white p-2.5 border shadow-sm space-y-2.5",
                    style=f"border-color: {media['border_tint']}",
                ),
                class_="md:col-span-5 min-w-0",
            ),
            div(
                div(
                    span(
                        class_="h-2.5 w-2.5 rounded-full",
                        style=f"background-color: {selected['color']}",
                    ),
                    span(
                        "Campus Sorting Guidance",
                        class_="text-[10px] font-extrabold uppercase tracking-wider text-[#14532D]",
                    ),
                    class_="flex items-center gap-2",
                ),
                div(
                    h3(
                        selected["name"],
                        class_="font-jakarta text-xl sm:text-2xl font-extrabold text-[#14231B] leading-tight",
                    ),
                    p(
                        f"{selected['short_description']}. {selected['preparation']}",
                        class_="mt-1 text-xs sm:text-sm text-[#55655C] leading-relaxed",
                    ),
                ),
                div(
                    span(
                        "Accepted Examples",
                        class_="block text-[10px] font-extrabold uppercase tracking-wider text-[#14532D]",
                    ),
                    div(
                        *[
                            span(
                                icons.check(11, "text-[#16A34A]"),
                                item,
                                class_="inline-flex items-center gap-1 rounded-full bg-white border border-[#DCE5DC] px-2.5 py-1 text-[11px] font-semibold text-[#2E3F35]",
                            )
                            for item in selected["accepts"]
                        ],
                        class_="flex flex-wrap gap-1.5",
                    ),
                    class_="space-y-1.5",
                ),
                div(
                    icons.alert_triangle(13, "text-[#C84F49] shrink-0 mt-0.5"),
                    div(
                        strong(
                            "Avoid / Not Accepted: ",
                            class_="font-bold uppercase tracking-wide text-[10px] mr-1",
                        ),
                        span(" · ".join(selected["avoids"])),
                        class_="text-[11px] leading-snug text-[#7E342F]",
                    ),
                    class_="rounded-xl bg-white/85 border border-[#F3D8D4] px-3 py-2 flex items-start gap-2",
                ),
                div(
                    a(
                        span(f"Read full {selected['name']} guide"),
                        icons.arrow_right(13),
                        href=f"/sorting-guide?category={selected['slug']}",
                        class_="inline-flex items-center gap-1.5 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-bold py-2 px-4 transition-colors",
                    ),
                    a(
                        span(f"Find {selected['name']} bin"),
                        href=f"/find-bin?category={selected['slug']}",
                        class_="inline-flex items-center gap-1.5 rounded-full border border-[#C8D8CE] bg-white hover:bg-[#F2F7F3] text-[#14532D] text-xs font-bold py-2 px-4 transition-colors",
                    ),
                    class_="flex flex-wrap items-center gap-2.5 pt-1",
                ),
                class_="md:col-span-7 min-w-0 space-y-3.5",
            ),
            class_="p-5 sm:p-7 grid grid-cols-1 md:grid-cols-12 gap-6 items-center h-full animate-fade-in",
        ),
        class_="lg:col-span-8 min-w-0 relative",
        style=f"background-color: {media['tint_bg']}",
    )

    return div(
        div(
            *tab_buttons,
            class_="lg:col-span-4 min-w-0 flex flex-col divide-y divide-[#E7EDE7] border-b lg:border-b-0 lg:border-r border-[#E1E8E1] bg-[#FAFBF9]",
            role="tablist",
            aria_label="Waste category options",
        ),
        detail_panel,
        id="home-category-showcase",
        class_="w-full rounded-2xl border border-[#DCE5DC] bg-white shadow-[0_10px_28px_rgba(20,83,45,0.04)] overflow-hidden grid grid-cols-1 lg:grid-cols-12",
    )


def _station_image_url(st: Optional[Dict[str, Any]]) -> Optional[str]:
    if not st:
        return None
    val = st.get("image_url") or st.get("photo_url")
    if isinstance(val, str) and val.strip():
        return val.strip()
    return None


def _build_station_summary(raw_st: Optional[Dict[str, Any]], norm_st: Optional[Dict[str, Any]]) -> str:
    if not raw_st or not norm_st:
        return "Campus recycling station"
    prefix = f"{norm_st['landmark']} · " if norm_st.get("landmark") else ""
    total_bins = int(norm_st.get("total_bins") or 0)
    avail_bins = int(norm_st.get("available_bins") or 0)
    if avail_bins > 0:
        return f"{prefix}{avail_bins} of {total_bins} bins available"
    if total_bins > 0:
        return f"{prefix}{total_bins} monitored {'compartment' if total_bins == 1 else 'compartments'}"
    return f"{prefix}Campus station" if prefix else "Campus recycling station"


def build_hero_carousel_slides(stations: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Build ordered hero spotlight slides from all active stations with valid photos."""
    def rank(st: Dict[str, Any]):
        sid = str(st.get("station_id") or "")
        name = str(st.get("name") or "")
        cal = has_valid_coordinates(st.get("latitude"), st.get("longitude"))
        return (
            1 if is_test_station(sid, name) else 0,
            0 if cal else 1,
            0 if st.get("is_online") else 1,
            name.lower(),
        )

    photo_stations = [st for st in stations if _station_image_url(st)]
    slides: List[Dict[str, str]] = []
    for st in sorted(photo_stations, key=rank):
        norm = normalize_station_for_locator(st)
        sid = str(st.get("station_id") or "")
        name = str(st.get("name") or sid or "Campus Station")
        slides.append(
            {
                "station_id": sid,
                "name": name,
                "image_url": _station_image_url(st) or LOCAL_CAMPUS_PLACEHOLDER,
                "summary": _build_station_summary(st, norm),
                "href": f"/stations/{quote(sid, safe='')}" if sid else "/find-bin",
            }
        )

    if not slides:
        primary_raw = pick_primary_campus_station(stations)
        primary_norm = normalize_station_for_locator(primary_raw) if primary_raw else None
        sid = str(primary_raw["station_id"]) if primary_raw else ""
        slides.append(
            {
                "station_id": sid,
                "name": str(primary_raw["name"]) if primary_raw else "Campus Station",
                "image_url": LOCAL_CAMPUS_PLACEHOLDER,
                "summary": _build_station_summary(primary_raw, primary_norm),
                "href": f"/stations/{quote(sid, safe='')}" if sid else "/find-bin",
            }
        )
    return slides


_HERO_CAROUSEL_JS = """
(function() {
  var dataEl = document.getElementById('hero-carousel-data');
  var cardEl = document.getElementById('hero-station-carousel');
  if (!dataEl || !cardEl) return;
  var slides = [];
  try { slides = JSON.parse(dataEl.textContent || '[]'); } catch (e) { slides = []; }
  if (!Array.isArray(slides) || slides.length <= 1) return;

  var imgs = cardEl.querySelectorAll('[data-hero-slide-img]');
  var dots = cardEl.querySelectorAll('[data-hero-dot]');
  var nameEl = document.getElementById('hero-carousel-name');
  var summaryEl = document.getElementById('hero-carousel-summary');
  var linkEl = document.getElementById('hero-carousel-link');
  var overlayTextEl = document.getElementById('hero-carousel-meta');

  var current = 0;
  var paused = false;
  var timer = null;

  function applySlide(nextIdx) {
    current = (nextIdx + slides.length) % slides.length;
    var slide = slides[current];
    imgs.forEach(function(imgEl, i) {
      var active = i === current;
      imgEl.classList.toggle('opacity-100', active);
      imgEl.classList.toggle('opacity-0', !active);
      imgEl.classList.toggle('scale-100', active);
      imgEl.classList.toggle('scale-[1.03]', !active);
      imgEl.setAttribute('aria-hidden', active ? 'false' : 'true');
    });
    dots.forEach(function(dotEl, i) {
      var active = i === current;
      dotEl.setAttribute('aria-current', active ? 'true' : 'false');
      dotEl.className = active
        ? 'h-2 w-5 rounded-full bg-[#D8ED8F] transition-all duration-300 shadow-sm'
        : 'h-2 w-2 rounded-full bg-white/65 hover:bg-white transition-all duration-300';
    });
    if (overlayTextEl) {
      overlayTextEl.classList.add('opacity-60');
      setTimeout(function() {
        if (nameEl) nameEl.textContent = slide.name;
        if (summaryEl) summaryEl.textContent = slide.summary;
        if (linkEl) {
          linkEl.setAttribute('href', slide.href);
          linkEl.setAttribute('aria-label', 'Inspect live station details for ' + slide.name);
        }
        overlayTextEl.classList.remove('opacity-60');
      }, 140);
    } else {
      if (nameEl) nameEl.textContent = slide.name;
      if (summaryEl) summaryEl.textContent = slide.summary;
      if (linkEl) {
        linkEl.setAttribute('href', slide.href);
        linkEl.setAttribute('aria-label', 'Inspect live station details for ' + slide.name);
      }
    }
  }

  function startTimer() {
    clearInterval(timer);
    timer = setInterval(function() {
      if (!paused && !document.hidden) applySlide(current + 1);
    }, 4500);
  }

  dots.forEach(function(dotEl) {
    dotEl.addEventListener('click', function() {
      var idx = parseInt(dotEl.getAttribute('data-hero-dot') || '0', 10);
      if (isFinite(idx)) {
        applySlide(idx);
        startTimer();
      }
    });
  });

  cardEl.addEventListener('mouseenter', function() { paused = true; });
  cardEl.addEventListener('mouseleave', function() { paused = false; });
  cardEl.addEventListener('focusin', function() { paused = true; });
  cardEl.addEventListener('focusout', function() { paused = false; });

  startTimer();
})();
"""


def render_home_page(
    *,
    stations: List[Dict[str, Any]],
    total_active_stations: int,
    total_waste_categories: int,
    active_step: str = "scan",
    selected_category: str = "plastic",
    current_user: Optional[Dict[str, Any]] = None,
) -> str:
    """Render the complete / SortSense homepage in pure Python SSR."""
    primary_raw = pick_primary_campus_station(stations)
    primary_norm = normalize_station_for_locator(primary_raw) if primary_raw else None

    hero_slides = build_hero_carousel_slides(stations)
    first_slide = hero_slides[0]
    hero_name = first_slide["name"]
    hero_href = first_slide["href"]
    hero_summary = first_slide["summary"]
    slides_json = json.dumps(hero_slides, ensure_ascii=False).replace("</", "<\\/")

    hero_img_layers = [
        img(
            src=slide["image_url"],
            alt=f"{slide['name']} campus recycling station",
            onerror=f"this.onerror=null;this.src='{LOCAL_CAMPUS_PLACEHOLDER}';",
            data_hero_slide_img=str(idx),
            aria_hidden="false" if idx == 0 else "true",
            class_=(
                "absolute inset-0 w-full h-full object-cover transition-all duration-700 ease-in-out "
                + ("opacity-100 scale-100" if idx == 0 else "opacity-0 scale-[1.03]")
            ),
        )
        for idx, slide in enumerate(hero_slides)
    ]

    carousel_dots = (
        div(
            *[
                button(
                    type="button",
                    data_hero_dot=str(idx),
                    aria_label=f"Preview {slide['name']}",
                    aria_current="true" if idx == 0 else "false",
                    class_=(
                        "h-2 w-5 rounded-full bg-[#D8ED8F] transition-all duration-300 shadow-sm"
                        if idx == 0
                        else "h-2 w-2 rounded-full bg-white/65 hover:bg-white transition-all duration-300"
                    ),
                )
                for idx, slide in enumerate(hero_slides)
            ],
            id="hero-carousel-dots",
            class_="absolute top-3.5 right-3.5 z-10 inline-flex items-center gap-1.5 rounded-full bg-[#0A291C]/55 backdrop-blur-md px-2.5 py-1.5 border border-white/15",
        )
        if len(hero_slides) > 1
        else None
    )

    hero_section = section(
        div(
            div(
                span(
                    span(class_="h-[2px] w-4 rounded-full bg-[#14532D]"),
                    "Smarter Sorting. Better Choices.",
                    class_="inline-flex items-center gap-2 text-[11px] font-semibold tracking-wider uppercase text-[#14532D]",
                ),
                h1(
                    "Every waste",
                    br(),
                    "has its ",
                    span("place.", class_="text-[#2E8A57]"),
                    class_="mt-3 font-jakarta text-3xl sm:text-4xl lg:text-5xl font-extrabold leading-[1.08] tracking-tight text-[#14231B]",
                ),
                p(
                    "One clear system for knowing what goes where—and where to find "
                    "the right bin nearby on campus.",
                    class_="mt-4 text-sm sm:text-base text-[#5B6B62] leading-relaxed max-w-md",
                ),
                div(
                    a(
                        span("Find a Bin"),
                        icons.arrow_right(15),
                        href="/find-bin",
                        class_="inline-flex items-center justify-center gap-2 min-h-[44px] px-6 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-sm font-semibold shadow-sm transition-all duration-200 hover:-translate-y-0.5",
                    ),
                    a(
                        span("See how it works"),
                        icons.arrow_down(14),
                        href="#process",
                        class_="inline-flex items-center justify-center gap-1.5 min-h-[44px] text-sm font-medium text-[#14532D] hover:text-[#0F3F22] px-3.5 rounded-full hover:bg-[#EAF3ED]/70 transition-colors",
                    ),
                    class_="mt-6 flex flex-wrap items-center gap-3 sm:gap-4",
                ),
                div(
                    span(icons.check(13, "text-[#2E8A57]"), "No account needed", class_="inline-flex items-center gap-1.5"),
                    span(icons.check(13, "text-[#2E8A57]"), "Public campus access", class_="inline-flex items-center gap-1.5"),
                    span(icons.check(13, "text-[#2E8A57]"), "Live bin telemetry", class_="inline-flex items-center gap-1.5"),
                    class_="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs font-medium text-[#5E6E65]",
                ),
                class_="w-full min-w-0",
            ),
            div(
                div(
                    *hero_img_layers,
                    div(
                        class_="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#0A3022]/55 via-transparent to-transparent"
                    ),
                    carousel_dots,
                    div(
                        span(
                            icons.map_pin(16),
                            class_="h-9 w-9 rounded-lg bg-[#14532D] text-white flex items-center justify-center shrink-0",
                        ),
                        div(
                            small(
                                "CAMPUS STATION",
                                class_="block text-[10px] font-bold uppercase tracking-wider text-[#65736A]",
                            ),
                            strong(
                                hero_name,
                                id="hero-carousel-name",
                                class_="block font-jakarta text-sm font-semibold text-[#14231B] truncate leading-snug",
                            ),
                            span(
                                hero_summary,
                                id="hero-carousel-summary",
                                class_="block text-[11px] font-medium text-[#14532D] truncate",
                            ),
                            id="hero-carousel-meta",
                            class_="min-w-0 flex-1 transition-opacity duration-200",
                        ),
                        a(
                            icons.arrow_right(14),
                            id="hero-carousel-link",
                            href=hero_href,
                            aria_label=f"Inspect live station details for {hero_name}",
                            class_="h-9 w-9 rounded-lg bg-[#EEF5F0] hover:bg-[#14532D] text-[#14532D] hover:text-white border border-[#DCE6DF] flex items-center justify-center shrink-0 transition-colors",
                        ),
                        class_="absolute bottom-3 left-3 right-3 sm:bottom-3.5 sm:left-3.5 sm:right-auto sm:min-w-[290px] sm:max-w-[360px] rounded-xl bg-white/95 backdrop-blur-md border border-black/10 p-3 shadow-lg flex items-center gap-3 z-10",
                    ),
                    raw(f'<script id="hero-carousel-data" type="application/json">{slides_json}</script>'),
                    id="hero-station-carousel",
                    class_="relative h-[300px] sm:h-[380px] lg:h-[430px] w-full rounded-2xl overflow-hidden bg-[#DCE6DC] border border-black/5 shadow-[0_18px_42px_rgba(15,52,38,0.11)]",
                ),
                class_="w-full min-w-0",
            ),
            class_="relative z-10 w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-12 grid grid-cols-1 lg:grid-cols-2 gap-8 lg:gap-12 items-center",
        ),
        class_="relative w-full flex-1 flex items-center py-8 sm:py-10 lg:py-12",
        aria_label="Introduction",
    )

    cat_count = total_waste_categories if total_waste_categories > 0 else 4
    st_count = total_active_stations if total_active_stations > 0 else len(stations)
    stat_band = section(
        div(
            p(
                "SortSense turns live campus sensing into ",
                strong("one clear next step.", class_="text-white font-semibold"),
                class_="m-0 text-sm text-[#BDD0C6] leading-relaxed",
            ),
            div(
                div(
                    strong(_two_digits(cat_count), class_="font-display text-xl sm:text-2xl font-extrabold text-[#D8ED8F] leading-none"),
                    span(f"waste {'category' if cat_count == 1 else 'categories'}", class_="text-[11px] sm:text-xs text-[#A8C0B4]"),
                    class_="flex flex-col sm:flex-row sm:items-baseline gap-0.5 sm:gap-1.5",
                ),
                div(
                    strong(_two_digits(st_count), class_="font-display text-xl sm:text-2xl font-extrabold text-[#D8ED8F] leading-none"),
                    span(f"active {'station' if st_count == 1 else 'stations'}", class_="text-[11px] sm:text-xs text-[#A8C0B4]"),
                    class_="flex flex-col sm:flex-row sm:items-baseline gap-0.5 sm:gap-1.5",
                ),
                div(
                    strong("01", class_="font-display text-xl sm:text-2xl font-extrabold text-[#D8ED8F] leading-none"),
                    span("mission", class_="text-[11px] sm:text-xs text-[#A8C0B4]"),
                    class_="flex flex-col sm:flex-row sm:items-baseline gap-0.5 sm:gap-1.5",
                ),
                class_="grid grid-cols-3 sm:flex sm:flex-wrap items-baseline gap-4 sm:gap-9 shrink-0",
            ),
            class_="w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-12 flex flex-col md:flex-row md:items-center justify-between gap-4 md:gap-8",
        ),
        class_="renew-stat-band w-full bg-[#0F4C35] text-white py-6 sm:py-7 shrink-0",
        aria_label="System statistics",
    )

    above_fold_hero = div(
        hero_section,
        stat_band,
        class_="hero-viewport-shell w-full min-h-[calc(100svh-68px)] md:min-h-[calc(100svh-76px)] flex flex-col justify-between bg-[#F7F8F4]",
    )

    process_section = section(
        div(
            div(
                div(
                    span("01", class_="font-jakarta text-xs font-extrabold text-[#97A69D] pt-1"),
                    div(
                        span(i_el(), "From confusion to confidence", class_="renew-kicker"),
                        h2(
                            "A simpler path from item to bin.",
                            class_="mt-1.5 font-jakarta text-2xl sm:text-3xl lg:text-4xl font-extrabold tracking-tight leading-tight text-[#14231B]",
                        ),
                    ),
                    class_="flex items-start gap-4",
                ),
                p(
                    "The physical station guides sorting in person. The web app helps you locate available bins before you walk.",
                    class_="text-xs sm:text-sm text-[#65736A] max-w-sm leading-relaxed",
                ),
                class_="flex flex-col lg:flex-row lg:items-end justify-between gap-4 mb-8 sm:mb-10",
            ),
            render_home_walkthrough(
                active_step=active_step,
                primary_raw=primary_raw,
                primary_norm=primary_norm,
            ),
            class_="w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-12",
        ),
        id="process",
        class_="w-full bg-[#F7F8F4] py-14 sm:py-16 lg:py-20",
        aria_label="How SortSense Works",
    )

    philosophy_section = section(
        div(
            div(
                img(
                    src=BINS_STORY_PHOTO,
                    alt="A row of neatly separated recycling bins on campus",
                    loading="lazy",
                    class_="w-full h-full object-cover",
                ),
                div(
                    class_="absolute inset-0 bg-gradient-to-t from-[#0D3A20]/50 via-transparent to-transparent pointer-events-none"
                ),
                class_="relative w-full h-[260px] sm:h-[320px] lg:h-[360px] rounded-2xl overflow-hidden shadow-lg border border-white/10",
            ),
            div(
                span(i_el(), "Useful technology, quietly working", class_="renew-kicker light"),
                h2(
                    "Not another dashboard. A better decision.",
                    class_="font-jakarta text-2xl sm:text-3xl lg:text-4xl font-extrabold tracking-tight leading-tight text-white",
                ),
                p(
                    "SortSense brings the information people actually need to the surface: "
                    "the likely category, the correct destination, and whether there is room when they arrive.",
                    class_="text-sm text-[#C3D6CC] leading-relaxed max-w-md",
                ),
                div(
                    div(
                        icons.bot(18, "text-[#D8ED8F] shrink-0 mt-0.5"),
                        div(
                            strong("Recognize", class_="block text-sm font-bold text-white"),
                            span("AI suggests a likely category in the camera area.", class_="text-xs text-[#B3C8BD]"),
                        ),
                        class_="py-2.5 flex items-start gap-3",
                    ),
                    div(
                        icons.lightbulb(18, "text-[#D8ED8F] shrink-0 mt-0.5"),
                        div(
                            strong("Guide", class_="block text-sm font-bold text-white"),
                            span("LEDs make the next action immediately visible.", class_="text-xs text-[#B3C8BD]"),
                        ),
                        class_="py-2.5 flex items-start gap-3",
                    ),
                    div(
                        icons.map_pin(18, "text-[#D8ED8F] shrink-0 mt-0.5"),
                        div(
                            strong("Locate", class_="block text-sm font-bold text-white"),
                            span("Live availability helps choose a station before walking.", class_="text-xs text-[#B3C8BD]"),
                        ),
                        class_="py-2.5 flex items-start gap-3",
                    ),
                    class_="divide-y divide-white/15 border-y border-white/15",
                ),
                div(
                    a(
                        span("Explore the locator"),
                        icons.arrow_right(14),
                        href="/find-bin",
                        class_="inline-flex items-center gap-1.5 text-xs font-bold text-[#D8ED8F] hover:text-white transition-colors py-1",
                    ),
                    class_="pt-1",
                ),
                class_="space-y-4 min-w-0",
            ),
            class_="w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-12 grid grid-cols-1 lg:grid-cols-2 gap-8 sm:gap-10 lg:gap-12 items-center",
        ),
        class_="w-full bg-[#14532D] text-white py-14 sm:py-16 lg:py-20",
        aria_label="Philosophy",
    )

    category_section = section(
        div(
            div(
                div(
                    span("02", class_="font-jakarta text-xs font-extrabold text-[#97A69D] pt-1"),
                    div(
                        span(i_el(), "Start with the item", class_="renew-kicker"),
                        h2(
                            "What are you holding?",
                            class_="mt-1.5 font-jakarta text-2xl sm:text-3xl lg:text-4xl font-extrabold tracking-tight leading-tight text-[#14231B]",
                        ),
                    ),
                    class_="flex items-start gap-4",
                ),
                a(
                    span("Full sorting guide"),
                    icons.arrow_right(14),
                    href="/sorting-guide",
                    class_="inline-flex items-center gap-1.5 text-xs font-bold text-[#14532D] hover:text-[#0F3F22] transition-colors py-1",
                ),
                class_="flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-7",
            ),
            render_home_category_showcase(selected_slug=selected_category),
            class_="w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-12",
        ),
        id="holding",
        class_="w-full bg-[#F7F8F4] py-14 sm:py-16 lg:py-20",
        aria_label="Category sorting preview",
    )

    final_cta = section(
        div(
            div(
                div(
                    span(
                        span(class_="h-[2px] w-4 rounded-full bg-current"),
                        "The next right choice is nearby",
                        class_="inline-flex items-center gap-2 text-[11px] font-semibold tracking-wider uppercase text-[#D8ED8F]",
                    ),
                    h2(
                        "Ready to find your bin?",
                        class_="font-jakarta text-xl sm:text-2xl font-bold leading-tight mt-1 text-white",
                    ),
                    class_="min-w-0",
                ),
                p(
                    "Choose a waste category, compare real-time availability, and open "
                    "directions to an active station across campus.",
                    class_="text-xs sm:text-sm text-[#B8CFC3] leading-relaxed max-w-md",
                ),
                a(
                    span("Find a Bin"),
                    icons.arrow_right(15),
                    href="/find-bin",
                    class_="shrink-0 inline-flex items-center justify-center gap-2 min-h-[44px] px-6 rounded-full bg-[#D8ED8F] hover:bg-[#CBE578] text-[#0F3F22] text-sm font-semibold shadow-xs transition-all duration-200 hover:-translate-y-0.5 whitespace-nowrap",
                ),
                class_="rounded-2xl bg-[#10442B] text-white px-6 py-7 sm:px-8 sm:py-8 shadow-[0_12px_30px_rgba(16,68,43,0.14)] flex flex-col lg:flex-row lg:items-center justify-between gap-5",
            ),
            class_="w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-12",
        ),
        class_="w-full bg-[#F7F8F4] pb-14 sm:pb-16",
        aria_label="Call to action",
    )

    content = main_el(
        above_fold_hero,
        process_section,
        philosophy_section,
        category_section,
        final_cta,
        class_="flex-1 w-full overflow-x-clip",
    )

    return render_page_shell(
        page_title="SortSense — Smart Campus Waste Sorting & Live Bin Telemetry",
        description="Find available campus recycling bins in real time and check AI-guided sorting rules.",
        active_path="/",
        content=content,
        current_user=current_user,
        extra_scripts=_HERO_CAROUSEL_JS if len(hero_slides) > 1 else None,
    )

