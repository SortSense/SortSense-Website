"""
Python SSR + HTMX Renderer for /sorting-guide (Campus Sorting Reference).

Provides server-rendered category cards backed by api/services/categories.py
with live HTMX search and category-pill filtering via /ssr/sorting-guide/cards.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from api.services.categories import list_categories, search_categories
from api.ui import icons
from api.ui.html import (
    Node,
    a,
    article,
    div,
    form,
    h1,
    h2,
    img,
    input_el,
    label,
    li,
    main_el,
    p,
    section,
    span,
    strong,
    ul,
)
from api.ui.layout import render_page_shell


def _normalize_selected(category: Optional[str]) -> str:
    cleaned = (category or "").strip().lower()
    valid = {c["slug"] for c in list_categories()}
    return cleaned if cleaned in valid else "all"


def _render_category_card(cat: Dict[str, Any]) -> Node:
    media = cat["media"]
    color = cat["color"]
    slug = cat["slug"]

    accepted_items = [
        li(
            icons.check(11, "text-[#16A34A] shrink-0"),
            span(item),
            class_="flex items-center gap-1.5",
        )
        for item in cat["accepts"]
    ]
    avoided_items = [
        li(
            icons.x_icon(11, "text-[#C84F49] shrink-0"),
            span(item),
            class_="flex items-center gap-1.5",
        )
        for item in cat["avoids"]
    ]

    return article(
        div(
            div(
                img(
                    src=media["image_url"],
                    alt=media["alt"],
                    loading="lazy",
                    class_="w-full h-full object-cover",
                ),
                div(
                    class_="absolute inset-0 bg-gradient-to-t from-black/45 via-transparent to-transparent pointer-events-none"
                ),
                span(
                    cat["name"],
                    class_="absolute top-2.5 left-2.5 inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white shadow-xs",
                    style=f"background-color: {color}",
                ),
                span(
                    media["quick_tip"],
                    class_="absolute bottom-2.5 left-2.5 right-2.5 text-[11px] font-semibold text-white/95 truncate",
                ),
                class_="relative h-[165px] sm:h-[185px] max-h-[180px] sm:max-h-[200px] w-full rounded-xl overflow-hidden bg-[#E9EFEA] border border-black/5",
            ),
            div(
                div(
                    span(
                        class_="h-2.5 w-2.5 rounded-full shrink-0",
                        style=f"background-color: {color}",
                    ),
                    h2(
                        cat["name"],
                        class_="font-jakarta text-lg font-semibold text-[#14231B]",
                    ),
                    class_="flex items-center gap-2",
                ),
                p(
                    f"{cat['short_description']}. {cat['description']}",
                    class_="mt-1 text-xs sm:text-sm text-[#55655C] leading-relaxed",
                ),
            ),
            div(
                div(
                    span(
                        icons.check(12),
                        "Accepted",
                        class_="inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-wide text-[#14532D]",
                    ),
                    ul(*accepted_items, class_="text-xs space-y-1 text-[#2E4237]"),
                    class_="rounded-xl bg-[#F2F9F4] border border-[#D8ECE0] p-3 space-y-1.5",
                ),
                div(
                    span(
                        icons.x_icon(12),
                        "Not Accepted",
                        class_="inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-wide text-[#A63A34]",
                    ),
                    ul(*avoided_items, class_="text-xs space-y-1 text-[#6C3430]"),
                    class_="rounded-xl bg-[#FFF6F5] border border-[#F7DCD8] p-3 space-y-1.5",
                ),
                class_="grid grid-cols-1 sm:grid-cols-2 gap-2.5",
            ),
            div(
                icons.shield_alert(14, "text-[#14532D] shrink-0 mt-0.5"),
                span(
                    strong("Before disposal: ", class_="font-semibold text-[#14231B]"),
                    cat["preparation"],
                ),
                class_="rounded-xl bg-[#F7F9F7] border border-[#E5ECE6] px-3 py-2 flex items-start gap-2 text-xs text-[#47574E]",
            ),
            class_="space-y-3.5",
        ),
        div(
            a(
                span(f"Find {cat['name']} bin"),
                icons.arrow_right(13),
                href=f"/find-bin?category={slug}",
                class_="inline-flex items-center justify-center gap-1.5 h-10 px-4 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold transition-colors shadow-xs",
            ),
            a(
                icons.map_pin(13),
                span("View nearby stations"),
                href="/find-bin",
                class_="inline-flex items-center justify-center gap-1.5 h-10 px-4 rounded-full border border-[#DCE5DC] bg-white hover:bg-[#F3F7F4] text-[#14532D] text-xs font-semibold transition-colors",
            ),
            class_="flex flex-wrap items-center gap-2 pt-2 border-t border-[#EDF1ED]",
        ),
        class_="bg-white rounded-2xl border border-[#DCE5DC] p-4 sm:p-5 flex flex-col justify-between gap-4 shadow-[0_1px_3px_rgba(20,83,45,0.03)] hover:border-[#B2CEBC] transition-colors animate-fade-in",
    )


def _render_filter_pills(selected_slug: str, query: str) -> Node:
    all_cats = list_categories()

    def pill_url(slug: str) -> str:
        params: Dict[str, str] = {}
        if slug != "all":
            params["category"] = slug
        if query.strip():
            params["query"] = query.strip()
        return "/sorting-guide" + (f"?{urlencode(params)}" if params else "")

    def ssr_url(slug: str) -> str:
        params = {"category": slug}
        if query.strip():
            params["query"] = query.strip()
        return "/ssr/sorting-guide/cards?" + urlencode(params)

    all_active = selected_slug == "all"
    pills: List[Node] = [
        a(
            icons.list_filter(12),
            span("All categories"),
            href=pill_url("all"),
            role="tab",
            aria_selected="true" if all_active else "false",
            hx_get=ssr_url("all"),
            hx_target="#guide-results-region",
            hx_swap="outerHTML",
            hx_push_url=pill_url("all"),
            class_=(
                "inline-flex items-center gap-1.5 rounded-full min-h-[38px] px-3.5 py-1.5 text-xs font-semibold border transition-colors "
                + (
                    "bg-[#14532D] border-[#14532D] text-white shadow-xs"
                    if all_active
                    else "bg-white border-[#DCE5DC] text-[#4E5E55] hover:border-[#A7C4B2] hover:text-[#14532D]"
                )
            ),
        )
    ]

    for cat in all_cats:
        slug = cat["slug"]
        is_active = selected_slug == slug
        pills.append(
            a(
                span(
                    class_="h-2 w-2 rounded-full shrink-0"
                    + (" ring-2 ring-white/45" if is_active else ""),
                    style=f"background-color: {cat['color']}",
                ),
                span(cat["name"]),
                href=pill_url(slug),
                role="tab",
                aria_selected="true" if is_active else "false",
                hx_get=ssr_url(slug),
                hx_target="#guide-results-region",
                hx_swap="outerHTML",
                hx_push_url=pill_url(slug),
                class_=(
                    "inline-flex items-center gap-1.5 rounded-full min-h-[38px] px-3.5 py-1.5 text-xs font-semibold border transition-colors "
                    + (
                        "bg-[#14532D] border-[#14532D] text-white shadow-xs"
                        if is_active
                        else "bg-white border-[#DCE5DC] text-[#4E5E55] hover:border-[#A7C4B2] hover:text-[#14532D]"
                    )
                ),
            )
        )

    return div(
        *pills,
        class_="flex flex-wrap items-center gap-2",
        role="tablist",
        aria_label="Filter sorting categories",
    )


def render_sorting_guide_results(
    query: str = "",
    category: Optional[str] = None,
) -> Node:
    """Render the HTMX-swappable search/pill toolbar + filtered category cards grid."""
    selected_slug = _normalize_selected(category)
    filtered = search_categories(query=query, category=selected_slug)

    toolbar = section(
        div(
            span(
                "Campus Sorting Reference",
                class_="inline-flex items-center gap-1.5 rounded-full bg-[#EAF4ED] border border-[#D1E6D7] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#14532D]",
            ),
            h1(
                "Know before you ",
                span("throw.", class_="text-[#14532D]"),
                class_="font-jakarta text-2xl sm:text-3xl lg:text-4xl font-bold leading-tight tracking-tight text-[#14231B]",
            ),
            p(
                "Search an item or filter by waste stream to check accepted examples, "
                "what to keep out, and where to find an available bin nearby.",
                class_="text-sm text-slate-600 max-w-2xl leading-relaxed",
            ),
            class_="space-y-1.5",
        ),
        div(
            form(
                input_el(type="hidden", name="category", value=selected_slug),
                label(
                    icons.search(14, "text-[#7A8A80] shrink-0"),
                    input_el(
                        type="search",
                        name="query",
                        value=query,
                        placeholder="Search an item (e.g. bottle, cardboard, tissues)...",
                        hx_get="/ssr/sorting-guide/cards",
                        hx_trigger="input changed delay:200ms, search",
                        hx_target="#guide-results-region",
                        hx_swap="outerHTML",
                        hx_include="closest form",
                        class_="w-full min-w-0 bg-transparent text-xs text-[#1A2620] placeholder:text-[#8A9890] focus:outline-none",
                    ),
                    class_="flex-1 min-w-0 md:max-w-sm h-10 px-3 rounded-xl border border-[#DCE5DC] bg-[#F8F9F6] focus-within:bg-white focus-within:border-[#14532D] focus-within:ring-2 focus-within:ring-[#14532D]/10 flex items-center gap-2 transition",
                ),
                action="/sorting-guide",
                method="get",
                class_="flex-1 min-w-0 md:max-w-sm",
            ),
            _render_filter_pills(selected_slug, query),
            class_="flex flex-col md:flex-row md:items-center gap-2.5",
        ),
        class_="bg-white rounded-2xl border border-[#DCE5DC] p-4 sm:p-5 shadow-[0_1px_3px_rgba(20,83,45,0.03)] space-y-4",
    )

    if not filtered:
        cards_section = section(
            icons.search(24, "text-[#8FA095] mx-auto"),
            h2(
                "No matching guidance found",
                class_="font-jakarta text-base font-bold text-[#14231B]",
            ),
            p(
                "Try searching for plastic, paper, metal, cans, or general waste.",
                class_="text-xs text-[#65736A]",
            ),
            a(
                "Reset filters",
                href="/sorting-guide",
                hx_get="/ssr/sorting-guide/cards?category=all",
                hx_target="#guide-results-region",
                hx_swap="outerHTML",
                hx_push_url="/sorting-guide",
                class_="mt-2 inline-flex items-center justify-center h-9 px-4 rounded-full bg-[#EAF3ED] text-[#14532D] text-xs font-bold hover:bg-[#DCECE1] transition-colors",
            ),
            class_="bg-white rounded-2xl border border-[#DCE5DC] p-10 text-center space-y-2",
        )
    else:
        grid_cls = (
            "grid gap-4 grid-cols-1 max-w-3xl"
            if len(filtered) == 1
            else "grid gap-4 grid-cols-1 md:grid-cols-2"
        )
        cards_section = section(
            *[_render_category_card(cat) for cat in filtered],
            aria_label="Waste category guides",
            class_=grid_cls,
        )

    return div(toolbar, cards_section, id="guide-results-region", class_="space-y-5")


def render_sorting_guide_page(
    query: str = "",
    category: Optional[str] = None,
    current_user: Optional[Dict[str, Any]] = None,
) -> str:
    """Render the full /sorting-guide SSR HTML document."""
    content = main_el(
        render_sorting_guide_results(query=query, category=category),
        class_="flex-1 w-full max-w-6xl mx-auto px-4 sm:px-6 lg:px-12 py-6 space-y-5 overflow-x-clip",
    )
    return render_page_shell(
        page_title="Campus Sorting Guide — SortSense",
        description="Search waste items and check accepted plastics, paper, metal, and general waste rules on campus.",
        active_path="/sorting-guide",
        content=content,
        current_user=current_user,
        body_class="min-h-screen w-full flex flex-col bg-[#F8F9F6] text-[#202A25] overflow-x-clip",
    )

