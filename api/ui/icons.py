"""
Inline SVG Icon Helpers for SortSense Python SSR Pages.

Provides Lucide-style stroke icons and the exact SortSense brand emblem
from components/ui/brand-logo.tsx with zero client-side JS icon runtime.
"""

from __future__ import annotations

from api.ui.html import RawHTML, raw


def _svg(paths: str, size: int = 16, class_: str = "") -> RawHTML:
    cls_attr = f' class="{class_}"' if class_ else ""
    return raw(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"{cls_attr}>'
        f"{paths}</svg>"
    )


def arrow_right(size: int = 15, class_: str = "") -> RawHTML:
    return _svg('<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>', size, class_)


def arrow_left(size: int = 15, class_: str = "") -> RawHTML:
    return _svg('<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>', size, class_)


def arrow_down(size: int = 15, class_: str = "") -> RawHTML:
    return _svg('<path d="M12 5v14"/><path d="m19 12-7 7-7-7"/>', size, class_)


def check(size: int = 13, class_: str = "") -> RawHTML:
    return _svg('<path d="M20 6 9 17l-5-5"/>', size, class_)


def check_circle(size: int = 13, class_: str = "") -> RawHTML:
    return _svg(
        '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
        size,
        class_,
    )


def x_icon(size: int = 13, class_: str = "") -> RawHTML:
    return _svg('<path d="M18 6 6 18"/><path d="m6 6 12 12"/>', size, class_)


def circle_x(size: int = 13, class_: str = "") -> RawHTML:
    return _svg(
        '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/>',
        size,
        class_,
    )


def circle_help(size: int = 13, class_: str = "") -> RawHTML:
    return _svg(
        '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/>'
        '<path d="M12 17h.01"/>',
        size,
        class_,
    )


def map_pin(size: int = 15, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"/>'
        '<circle cx="12" cy="10" r="3"/>',
        size,
        class_,
    )


def map_pin_off(size: int = 20, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M12.75 7.09a3 3 0 0 1 2.16 2.16"/><path d="M17.072 17.072c-1.634 2.17-3.527 3.912-4.471 4.727a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 1.432-4.568"/>'
        '<path d="m2 2 20 20"/><path d="M8.475 2.818A8 8 0 0 1 20 10c0 1.183-.31 2.377-.81 3.533"/>',
        size,
        class_,
    )


def navigation(size: int = 14, class_: str = "") -> RawHTML:
    return _svg('<polygon points="3 11 22 2 13 21 11 13 3 11"/>', size, class_)


def refresh_cw(size: int = 14, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/>'
        '<path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/>'
        '<path d="M8 16H3v5"/>',
        size,
        class_,
    )


def clock(size: int = 14, class_: str = "") -> RawHTML:
    return _svg('<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>', size, class_)


def search(size: int = 14, class_: str = "") -> RawHTML:
    return _svg('<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>', size, class_)


def list_filter(size: int = 13, class_: str = "") -> RawHTML:
    return _svg('<path d="M3 6h18"/><path d="M7 12h10"/><path d="M10 18h4"/>', size, class_)


def shield_alert(size: int = 14, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>'
        '<path d="M12 8v4"/><path d="M12 16h.01"/>',
        size,
        class_,
    )


def alert_triangle(size: int = 14, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/>'
        '<path d="M12 9v4"/><path d="M12 17h.01"/>',
        size,
        class_,
    )


def alert_circle(size: int = 24, class_: str = "") -> RawHTML:
    return _svg(
        '<circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/>'
        '<line x1="12" x2="12.01" y1="16" y2="16"/>',
        size,
        class_,
    )


def camera(size: int = 16, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/>'
        '<circle cx="12" cy="13" r="3"/>',
        size,
        class_,
    )


def scan_line(size: int = 16, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/>'
        '<path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/>'
        '<path d="M7 12h10"/>',
        size,
        class_,
    )


def lightbulb(size: int = 16, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/>'
        '<path d="M9 18h6"/><path d="M10 22h4"/>',
        size,
        class_,
    )


def locate_fixed(size: int = 16, class_: str = "") -> RawHTML:
    return _svg(
        '<line x1="2" x2="5" y1="12" y2="12"/><line x1="19" x2="22" y1="12" y2="12"/>'
        '<line x1="12" x2="12" y1="2" y2="5"/><line x1="12" x2="12" y1="19" y2="22"/>'
        '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="3"/>',
        size,
        class_,
    )


def signal_icon(size: int = 13, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M2 20h.01"/><path d="M7 20v-4"/><path d="M12 20v-8"/>'
        '<path d="M17 20V8"/><path d="M22 4v16"/>',
        size,
        class_,
    )


def bot(size: int = 18, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M12 8V4H8"/><rect width="16" height="12" x="4" y="8" rx="2"/>'
        '<path d="M2 14h2"/><path d="M20 14h2"/><path d="M15 13v2"/><path d="M9 13v2"/>',
        size,
        class_,
    )


def info_icon(size: int = 16, class_: str = "") -> RawHTML:
    return _svg(
        '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
        size,
        class_,
    )


def menu_icon(size: int = 18, class_: str = "") -> RawHTML:
    return _svg(
        '<line x1="4" x2="20" y1="12" y2="12"/><line x1="4" x2="20" y1="6" y2="6"/>'
        '<line x1="4" x2="20" y1="18" y2="18"/>',
        size,
        class_,
    )


def sparkles(size: int = 14, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/>',
        size,
        class_,
    )


def chevron_right(size: int = 16, class_: str = "") -> RawHTML:
    return _svg('<path d="m9 18 6-6-6-6"/>', size, class_)


def chevron_down(size: int = 16, class_: str = "") -> RawHTML:
    return _svg('<path d="m6 9 6 6 6-6"/>', size, class_)


def layout_dashboard(size: int = 14, class_: str = "") -> RawHTML:
    return _svg(
        '<rect width="7" height="9" x="3" y="3" rx="1"/>'
        '<rect width="7" height="5" x="14" y="3" rx="1"/>'
        '<rect width="7" height="9" x="14" y="12" rx="1"/>'
        '<rect width="7" height="5" x="3" y="16" rx="1"/>',
        size,
        class_,
    )


def log_out(size: int = 14, class_: str = "") -> RawHTML:
    return _svg(
        '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>'
        '<polyline points="16 17 21 12 16 7"/><line x1="21" x2="9" y1="12" y2="12"/>',
        size,
        class_,
    )


def brand_logo_svg() -> RawHTML:
    """Exact SortSense SVG emblem matching components/ui/brand-logo.tsx."""
    return raw(
        '<svg class="logo-symbol" viewBox="0 0 42 42" aria-hidden="true">'
        '<path d="M21 5.5c7.9 0 14.4 5.6 15.9 13.1l-6 1.2A10.2 10.2 0 0 0 21 11.6h-2.5l3.7 3.8-4.3 4.2-9.7-9.8L18 0l4.2 4.3-1.3 1.2Z" fill="currentColor"/>'
        '<path d="M21 36.5c-7.9 0-14.4-5.6-15.9-13.1l6-1.2a10.2 10.2 0 0 0 9.9 8.2h2.5l-3.7-3.8 4.3-4.2 9.7 9.8L24 42l-4.2-4.3 1.3-1.2Z" fill="currentColor" opacity=".62"/>'
        '<circle cx="21" cy="21" r="3.2" fill="currentColor"/>'
        '<path d="M21 15.5v3M21 23.5v3M15.5 21h3M23.5 21h3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>'
        "</svg>"
    )

