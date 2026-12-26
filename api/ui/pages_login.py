"""
Pure-Python SSR Renderer for /login (SortSense Staff Portal Sign In).

Matches the exact clean Forest & Sage aesthetic, ambient glow orbs, subtle
campus topographic dot-grid SVG, and role-based access card while posting
directly to POST /ssr/auth/sign-in to set Supabase session cookies cleanly.
"""

from __future__ import annotations

from typing import Optional

from api.ui import icons
from api.ui.html import (
    a,
    body,
    button,
    code,
    div,
    form,
    h1,
    head,
    html_doc,
    input_el,
    label,
    link,
    main_el,
    meta,
    p,
    raw,
    script,
    span,
    style,
    title,
)
from api.ui.layout import SHARED_SSR_CSS, TAILWIND_CONFIG_JS, render_brand_logo

_TOPO_DOT_SVG = """
<svg aria-hidden="true" class="pointer-events-none absolute inset-0 h-full w-full text-[#14532D] opacity-[0.055]" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <pattern id="sortsense-login-dots" width="28" height="28" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1.15" fill="currentColor"></circle>
    </pattern>
  </defs>
  <rect width="100%" height="100%" fill="url(#sortsense-login-dots)"></rect>
  <g fill="none" stroke="currentColor" stroke-width="1.25" opacity="0.7">
    <path d="M-120 180 C 160 90, 340 280, 640 160 S 1120 120, 1520 230"></path>
    <path d="M-100 240 C 200 150, 380 340, 680 220 S 1140 180, 1540 290"></path>
    <path d="M-80 620 C 220 520, 440 720, 780 590 S 1220 510, 1560 640"></path>
    <path d="M-60 690 C 260 590, 480 790, 820 660 S 1260 580, 1580 710"></path>
  </g>
</svg>
"""

_MAIL_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
    'class="w-4 h-4 text-[#65736A] absolute left-3 top-3 pointer-events-none" aria-hidden="true">'
    '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>'
    "</svg>"
)

_LOCK_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
    'class="w-4 h-4 text-[#65736A] absolute left-3 top-3 pointer-events-none" aria-hidden="true">'
    '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>'
    "</svg>"
)

_SHIELD_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" '
    'class="w-3.5 h-3.5 text-[#14532D] shrink-0" aria-hidden="true">'
    '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>'
    "</svg>"
)

_LOGIN_FORM_JS = """
(function() {
  var f = document.getElementById('staff-login-form');
  var btn = document.getElementById('staff-login-submit');
  if (f && btn) {
    f.addEventListener('submit', function() {
      btn.disabled = true;
      btn.textContent = 'Authenticating...';
    });
  }
})();
"""


def render_login_page(
    *,
    error_message: Optional[str] = None,
    email_value: str = "",
    next_path: str = "/dashboard",
) -> str:
    """Render the complete /login Staff Portal Sign In page in pure Python."""
    error_banner = (
        div(
            icons.alert_triangle(16, "shrink-0"),
            span(error_message),
            role="alert",
            class_="p-3 bg-[#FFF0EE] border border-[#FADAD7] rounded-xl text-xs text-[#C84F49] flex items-center gap-2",
        )
        if error_message
        else None
    )

    page_main = main_el(
        div(
            aria_hidden="true",
            class_="pointer-events-none absolute -top-28 -left-24 h-96 w-96 rounded-full bg-emerald-800/10 blur-3xl",
        ),
        div(
            aria_hidden="true",
            class_="pointer-events-none absolute -bottom-28 -right-24 h-[26rem] w-[26rem] rounded-full bg-lime-300/15 blur-3xl",
        ),
        div(
            aria_hidden="true",
            class_="pointer-events-none absolute top-1/3 right-1/4 h-72 w-72 rounded-full bg-emerald-700/[0.06] blur-3xl",
        ),
        raw(_TOPO_DOT_SVG),
        div(
            a(
                icons.arrow_left(14),
                span("Back to Home"),
                href="/",
                class_="inline-flex items-center gap-1.5 rounded-full border border-emerald-950/10 bg-white/85 backdrop-blur-sm px-3.5 py-1.5 text-xs font-semibold text-[#14532D] shadow-sm hover:bg-white hover:border-[#14532D]/30 transition-colors",
            ),
            class_="relative z-10 w-full max-w-md mb-4 sm:fixed sm:top-6 sm:left-6 sm:w-auto sm:mb-0",
        ),
        div(
            div(
                div(render_brand_logo(False), class_="flex justify-center mb-2"),
                h1("Staff Portal Sign In", class_="text-xl font-bold text-[#14231B] font-jakarta"),
                p(
                    "Access the SortSense university operations console",
                    class_="text-xs text-[#65736A] m-0",
                ),
                class_="text-center space-y-2",
            ),
            form(
                input_el(type="hidden", name="next", value=next_path),
                div(
                    label(
                        "Email Address",
                        for_="email",
                        class_="block text-xs font-semibold text-[#202A25] mb-1.5",
                    ),
                    div(
                        input_el(
                            id="email",
                            name="email",
                            type="email",
                            value=email_value,
                            placeholder="staff@university.edu",
                            required=True,
                            autocomplete="email",
                            class_="w-full pl-9 pr-3 py-2.5 text-xs rounded-xl border border-[#DCE5DC] bg-[#F8F9F6] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] text-[#202A25] transition-all",
                        ),
                        raw(_MAIL_SVG),
                        class_="relative",
                    ),
                ),
                div(
                    label(
                        "Password",
                        for_="password",
                        class_="block text-xs font-semibold text-[#202A25] mb-1.5",
                    ),
                    div(
                        input_el(
                            id="password",
                            name="password",
                            type="password",
                            placeholder="••••••••••••",
                            required=True,
                            autocomplete="current-password",
                            class_="w-full pl-9 pr-3 py-2.5 text-xs rounded-xl border border-[#DCE5DC] bg-[#F8F9F6] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#14532D]/15 focus:border-[#14532D] text-[#202A25] transition-all",
                        ),
                        raw(_LOCK_SVG),
                        class_="relative",
                    ),
                ),
                error_banner,
                button(
                    "Sign In to Console",
                    id="staff-login-submit",
                    type="submit",
                    class_="w-full mt-2 inline-flex items-center justify-center h-11 px-5 rounded-full bg-[#14532D] hover:bg-[#0F3F22] text-white text-xs font-semibold shadow-sm transition-colors disabled:opacity-60",
                ),
                id="staff-login-form",
                action="/ssr/auth/sign-in",
                method="post",
                class_="space-y-4",
            ),
            div(
                div(
                    raw(_SHIELD_SVG),
                    span("Role-Based Access"),
                    class_="flex items-center gap-1.5 font-bold text-[#14231B]",
                ),
                p(
                    "Supports authenticated ",
                    code("ADMIN", class_="px-1 py-0.5 rounded bg-white border border-[#E2EAE2] text-[10px]"),
                    " and ",
                    code("JANITOR", class_="px-1 py-0.5 rounded bg-white border border-[#E2EAE2] text-[10px]"),
                    " accounts via Supabase Auth and the ",
                    code("profiles", class_="px-1 py-0.5 rounded bg-white border border-[#E2EAE2] text-[10px]"),
                    " table.",
                    class_="m-0 leading-relaxed",
                ),
                class_="p-3 rounded-xl bg-[#F6F8F5] border border-[#E2EAE2] text-[11px] text-[#65736A] space-y-1",
            ),
            class_="relative z-10 w-full max-w-md rounded-2xl bg-white/95 backdrop-blur-sm p-6 sm:p-8 border border-emerald-950/10 shadow-xl space-y-6",
        ),
        class_="relative flex min-h-screen w-full flex-col items-center justify-center overflow-hidden bg-[#F8F9F6] px-4 py-10 sm:py-12",
    )

    return html_doc(
        head(
            meta(charset="utf-8"),
            meta(name="viewport", content="width=device-width, initial-scale=1.0"),
            title("Staff Portal Sign In — SortSense"),
            meta(name="description", content="Sign in to the SortSense Campus Operations Console."),
            link(rel="icon", href="/icon.svg", type="image/svg+xml"),
            link(rel="preconnect", href="https://fonts.googleapis.com"),
            link(rel="preconnect", href="https://fonts.gstatic.com", crossorigin=True),
            link(
                rel="stylesheet",
                href=(
                    "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700"
                    "&family=Manrope:wght@600;700;800"
                    "&family=Plus+Jakarta+Sans:wght@500;600;700;800&display=swap"
                ),
            ),
            script(src="https://cdn.tailwindcss.com"),
            script(TAILWIND_CONFIG_JS),
            style(SHARED_SSR_CSS),
        ),
        body(
            page_main,
            script(_LOGIN_FORM_JS),
            class_="min-h-screen w-full bg-[#F8F9F6] text-[#202A25] overflow-x-clip",
        ),
    )
