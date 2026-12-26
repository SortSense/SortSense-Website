"""
Shared Forest & Sage HTML Document Shell, Navbar, and Footer for Python SSR Pages.

Matches components/shell/public-header.tsx and public-footer.tsx cleanly:
  - Navbar links: Home (/), Find a Bin (/find-bin), Sorting Guide (/sorting-guide)
  - Right actions: Authenticated Profile Avatar dropdown (or Sign In when logged out) + Find a Bin (/find-bin)
  - Footer links: Find a Bin (/find-bin), Sorting Guide (/sorting-guide), Staff Access (/login)
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from api.ui import icons
from api.ui.html import (
    ChildType,
    Node,
    a,
    b,
    body,
    button,
    div,
    footer,
    form,
    head,
    header,
    html_doc,
    input_el,
    link,
    meta,
    nav,
    p,
    script,
    span,
    strong,
    style,
    title,
)

SHARED_SSR_CSS = """
:root {
  --forest: #176b45;
  --forest-dark: #0f4c35;
  --green: #48a868;
  --teal: #38a6a0;
  --lime: #d8ed8f;
  --canvas: #f7f8f4;
  --surface: #ffffff;
  --ink: #202a25;
  --muted: #65736a;
  --line: #e1e8e1;
  --amber: #c48419;
  --amber-soft: #fff6e4;
  --red: #c84f49;
  --red-soft: #fff0ee;
  --gray-soft: #eff2ef;
}
* {
  box-sizing: border-box;
  scrollbar-width: thin;
  scrollbar-color: rgba(20, 83, 45, 0.22) transparent;
}
*::-webkit-scrollbar {
  width: 6px;
  height: 6px;
}
*::-webkit-scrollbar-track {
  background: transparent;
}
*::-webkit-scrollbar-button {
  display: none;
  width: 0;
  height: 0;
}
*::-webkit-scrollbar-corner {
  background: transparent;
}
*::-webkit-scrollbar-thumb {
  background-color: rgba(20, 83, 45, 0.22);
  border-radius: 9999px;
  border: 1px solid transparent;
  background-clip: padding-box;
}
*::-webkit-scrollbar-thumb:hover {
  background-color: rgba(20, 83, 45, 0.40);
}
.scrollbar-none {
  scrollbar-width: none;
  -ms-overflow-style: none;
}
.scrollbar-none::-webkit-scrollbar {
  display: none;
  width: 0;
  height: 0;
}
.mobile-h-scroll {
  -webkit-overflow-scrolling: touch;
  scrollbar-width: none;
  -ms-overflow-style: none;
}
.mobile-h-scroll::-webkit-scrollbar {
  display: none;
  width: 0;
  height: 0;
}
.table-scroll-container {
  max-width: 100%;
  -webkit-overflow-scrolling: touch;
  text-align: left;
}
@media (max-width: 767px) {
  *::-webkit-scrollbar {
    width: 4px;
    height: 4px;
  }
}
.ss-select {
  -webkit-appearance: none;
  -moz-appearance: none;
  appearance: none;
  background-image: none;
}
.ss-select::-ms-expand {
  display: none;
}
html {
  margin: 0;
  padding: 0;
  width: 100%;
  max-width: 100%;
  scroll-behavior: smooth;
  scroll-padding-top: 96px;
  overflow-x: clip;
}
body {
  margin: 0;
  padding: 0;
  width: 100%;
  max-width: 100%;
  min-height: 100vh;
  overflow-x: clip;
  background: var(--canvas);
  color: var(--ink);
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}
img, svg { max-width: 100%; }
.font-jakarta { font-family: 'Plus Jakarta Sans', 'Manrope', sans-serif; }
.font-display { font-family: 'Manrope', sans-serif; }
.page-width { width: 100%; max-width: 72rem; margin-inline: auto; padding-inline: 1rem; }
@media (min-width: 640px) { .page-width { padding-inline: 1.5rem; } }
@media (min-width: 1024px) { .page-width { padding-inline: 3rem; } }
.site-header-wrapper {
  position: sticky; top: 0; z-index: 1050; width: 100%; height: 76px;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
  pointer-events: none; transition: height 0.3s cubic-bezier(0.16, 1, 0.3, 1);
}
.site-header {
  pointer-events: auto; width: 100%; height: 76px; display: flex; align-items: center;
  position: relative; background: rgba(247, 248, 244, 0.96);
  border-bottom: 1px solid rgba(225, 232, 225, 0.9);
  backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
  transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);
}
.site-header.is-scrolled {
  margin-top: 8px; margin-inline: auto; height: 56px; max-width: min(1160px, calc(100% - 24px));
  border-radius: 9999px; background: rgba(255, 255, 255, 0.96);
  border: 1px solid rgba(225, 232, 225, 0.95);
  backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
  box-shadow: 0 12px 32px rgba(15, 76, 53, 0.12), 0 2px 6px rgba(0, 0, 0, 0.05);
}
.site-header.is-scrolled .site-header-inner {
  padding-left: 1rem;
  padding-right: 0.5rem;
  padding-top: 0.5rem;
  padding-bottom: 0.5rem;
}
.site-header.header-docked.is-scrolled {
  margin-top: 0; height: 76px; max-width: 100%;
  border-radius: 0; background: rgba(247, 248, 244, 0.98);
  border: 0; border-bottom: 1px solid rgba(225, 232, 225, 0.95);
  box-shadow: 0 4px 16px rgba(15, 76, 53, 0.04);
}
.site-header.header-docked.is-scrolled .site-header-inner {
  padding-left: 1rem;
  padding-right: 1rem;
  padding-top: 0;
  padding-bottom: 0;
}
@media (min-width: 640px) {
  .site-header.header-docked.is-scrolled .site-header-inner { padding-inline: 1.5rem; }
}
@media (min-width: 1024px) {
  .site-header.header-docked.is-scrolled .site-header-inner { padding-inline: 2.5rem; }
}
.logo { display: inline-flex; align-items: center; gap: 8px; color: var(--forest); text-decoration: none; }
.logo-symbol { width: 30px; height: 30px; flex: 0 0 auto; }
.logo-word { color: var(--ink); font-family: 'Manrope', sans-serif; font-size: 17px; font-weight: 600; letter-spacing: -0.6px; }
@media (min-width: 640px) {
  .logo { gap: 10px; }
  .logo-symbol { width: 35px; height: 35px; }
  .logo-word { font-size: 19px; letter-spacing: -0.8px; }
}
.logo-word b { color: var(--forest); font-weight: 800; }
.logo-reversed { color: var(--lime); }
.logo-reversed .logo-word { color: #ffffff; }
.logo-reversed .logo-word b { color: var(--lime); }
.site-nav { display: flex; align-items: center; gap: 20px; white-space: nowrap; }
.site-nav > a { color: var(--muted); font-size: 14px; font-weight: 600; text-decoration: none; transition: color .2s ease; white-space: nowrap; }
.site-nav > a:hover, .site-nav > a.active { color: var(--forest); }
@media (min-width: 1024px) {
  .site-nav { gap: 28px; }
}
@media (max-width: 767px) {
  .site-header-wrapper, .site-header, .site-header.header-docked.is-scrolled { height: 68px; }
  .site-nav {
    display: none; position: absolute; top: calc(100% + 8px); left: 12px; right: 12px;
    padding: 14px; flex-direction: column; align-items: stretch; gap: 4px;
    background: rgba(255, 255, 255, 0.98); border: 1px solid var(--line); border-radius: 18px;
    box-shadow: 0 18px 45px rgba(25, 61, 44, 0.14); z-index: 60;
  }
  .site-nav.is-open { display: flex; }
  .site-nav > a { padding: 11px 14px; border-radius: 12px; min-height: 44px; display: flex; align-items: center; }
  .site-nav > a:hover, .site-nav > a.active { background: #f2f7f3; }
}
.avatar-dropdown-panel { display: none; }
.avatar-menu-container.is-open .avatar-dropdown-panel,
.avatar-menu-container:hover .avatar-dropdown-panel { display: block; }
.site-footer {
  width: 100%;
  color: white;
  background: #0c3727;
}
.site-footer-inner {
  width: 100%; max-width: 72rem; margin-inline: auto;
  padding: 44px 1rem;
  display: grid; grid-template-columns: 1fr; align-items: start; gap: 28px;
}
@media (min-width: 640px) { .site-footer-inner { padding: 48px 1.5rem; } }
@media (min-width: 1024px) {
  .site-footer-inner {
    padding: 48px 3rem;
    grid-template-columns: 1fr 1.25fr auto;
    align-items: center;
    gap: 48px;
  }
}
.site-footer-brand p { margin: 10px 0 0; color: #9db6aa; font-size: 12px; }
.footer-note strong, .footer-note span { display: block; }
.footer-note strong { color: var(--lime); font-size: 12px; }
.footer-note span { max-width: 430px; margin-top: 6px; color: #91aa9e; font-size: 11px; line-height: 1.55; }
.footer-links { display: flex; gap: 18px; flex-wrap: wrap; }
.footer-links a { color: #c1d2ca; font-size: 12px; font-weight: 600; text-decoration: none; padding-block: 4px; }
.footer-links a:hover { color: #ffffff; }
.renew-kicker {
  display: inline-flex; align-items: center; gap: 8px; color: var(--forest);
  text-transform: uppercase; font-size: 11px; line-height: 1.4; font-weight: 800; letter-spacing: 1.4px;
}
.renew-kicker i { width: 18px; height: 2px; background: currentColor; display: inline-block; }
.renew-kicker.light { color: var(--lime); }
.renew-stat-band { width: 100%; color: white; background: var(--forest-dark); }
.hero-viewport-shell {
  width: 100%;
  min-height: calc(100vh - 68px);
  min-height: calc(100svh - 68px);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}
@media (min-width: 768px) {
  .hero-viewport-shell {
    min-height: calc(100vh - 76px);
    min-height: calc(100svh - 76px);
  }
}
.walkthrough-col { height: 100%; }
@media (min-width: 1024px) {
  .walkthrough-col { height: 510px; }
}
.scan-laser-line {
  position: absolute; left: 15%; right: 15%; height: 2px;
  background: linear-gradient(90deg, transparent, var(--lime), transparent);
  box-shadow: 0 0 12px var(--lime); animation: scan-sweep 3s ease-in-out infinite;
}
@keyframes scan-sweep { 0%, 100% { top: 25%; opacity: 0.4; } 50% { top: 75%; opacity: 1; } }
@keyframes lamp-pulse { 0%, 100% { transform: scale(1); opacity: 0.7; } 50% { transform: scale(1.3); opacity: 0.2; } }
.lamp-glow { position: absolute; inset: -4px; border-radius: 50%; background: rgba(56,166,160,0.35); animation: lamp-pulse 1.8s infinite ease-in-out; }
.animate-fade-in { animation: fadeIn 0.28s cubic-bezier(0.16, 1, 0.3, 1) forwards; }
@keyframes fadeIn { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }
"""

TAILWIND_CONFIG_JS = """
tailwind.config = {
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'sans-serif'],
        display: ['Manrope', 'sans-serif'],
        jakarta: ['Plus Jakarta Sans', 'Manrope', 'sans-serif'],
      },
      colors: {
        forest: '#176b45',
        'forest-dark': '#0f4c35',
        teal: '#38a6a0',
        lime: '#d8ed8f',
        canvas: '#f7f8f4',
      }
    }
  }
};
"""

HEADER_SCROLL_AND_MENU_JS = """
(function() {
  var hdr = document.getElementById('site-header');
  var wrap = document.getElementById('site-header-wrapper');
  function onScroll() {
    var scrolled = window.scrollY > 24;
    if (hdr) hdr.classList.toggle('is-scrolled', scrolled);
    if (wrap) wrap.classList.toggle('is-scrolled', scrolled);
  }
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  var btn = document.getElementById('mobile-menu-toggle');
  var menu = document.getElementById('primary-nav');
  if (btn && menu) {
    btn.addEventListener('click', function(e) {
      e.stopPropagation();
      var open = menu.classList.toggle('is-open');
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    menu.querySelectorAll('a').forEach(function(linkEl) {
      linkEl.addEventListener('click', function() {
        menu.classList.remove('is-open');
        btn.setAttribute('aria-expanded', 'false');
      });
    });
    document.addEventListener('mousedown', function(e) {
      if (!menu.contains(e.target) && !btn.contains(e.target)) {
        menu.classList.remove('is-open');
        btn.setAttribute('aria-expanded', 'false');
      }
    });
    document.addEventListener('keydown', function(e) {
      if (e.key === 'Escape') {
        menu.classList.remove('is-open');
        btn.setAttribute('aria-expanded', 'false');
      }
    });
  }

  var avatarWrap = document.getElementById('ssr-avatar-menu');
  var avatarBtn = document.getElementById('ssr-avatar-toggle');
  if (avatarWrap && avatarBtn) {
    avatarBtn.addEventListener('click', function(e) {
      e.stopPropagation();
      var open = avatarWrap.classList.toggle('is-open');
      avatarBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    document.addEventListener('mousedown', function(e) {
      if (!avatarWrap.contains(e.target)) {
        avatarWrap.classList.remove('is-open');
        avatarBtn.setAttribute('aria-expanded', 'false');
      }
    });
    document.addEventListener('keydown', function(e) {
      if (e.key === 'Escape') {
        avatarWrap.classList.remove('is-open');
        avatarBtn.setAttribute('aria-expanded', 'false');
      }
    });
  }

  // Lightweight hover/touchstart prefetch for primary internal links so clicks feel instant
  var prefetched = {};
  function prefetchUrl(href) {
    if (!href || prefetched[href] || href === window.location.pathname) return;
    if (href.indexOf('/') !== 0 || href.indexOf('//') === 0 || href.indexOf('/ssr/') === 0) return;
    prefetched[href] = true;
    var link = document.createElement('link');
    link.rel = 'prefetch';
    link.href = href;
    document.head.appendChild(link);
  }
  document.querySelectorAll('#site-header a[href^="/"]').forEach(function(aEl) {
    var href = aEl.getAttribute('href');
    if (!href || href.indexOf('#') !== -1) return;
    aEl.addEventListener('mouseenter', function() { prefetchUrl(href); }, { passive: true, once: true });
    aEl.addEventListener('touchstart', function() { prefetchUrl(href); }, { passive: true, once: true });
  });
})();
"""


def _role_badge_classes(role: str) -> str:
    if role == "ADMIN":
        return "bg-[#E9F3ED] text-[#14532D]"
    if role == "JANITOR":
        return "bg-amber-100 text-amber-800"
    return "bg-slate-100 text-slate-700"


def render_brand_logo(reversed_theme: bool = False) -> Node:
    cls = "logo logo-reversed" if reversed_theme else "logo"
    return a(
        icons.brand_logo_svg(),
        span(b("Sort"), "Sense", class_="logo-word"),
        href="/",
        class_=cls,
        aria_label="SortSense home",
    )


def _render_sign_out_form(next_path: str, button_class: str) -> Node:
    return form(
        input_el(type="hidden", name="next", value=next_path),
        button(
            icons.log_out(14),
            span("Sign Out"),
            type="submit",
            class_=button_class,
        ),
        action="/ssr/auth/sign-out",
        method="post",
        class_="w-full",
    )


def render_public_header(
    active_path: str = "/",
    current_user: Optional[Dict[str, Any]] = None,
    docked: bool = False,
) -> Node:
    nav_links = [
        ("/", "Home"),
        ("/find-bin", "Find a Bin"),
        ("/sorting-guide", "Sorting Guide"),
    ]
    nav_items = [
        a(
            label_text,
            href=href,
            class_="active" if active_path == href else None,
        )
        for href, label_text in nav_links
    ]

    if current_user:
        role = str(current_user.get("role") or "USER")
        is_staff = bool(current_user.get("is_staff"))
        full_name = str(current_user.get("full_name") or "Campus User")
        email = str(current_user.get("email") or "")
        initials = str(current_user.get("initials") or "U")
        badge_cls = _role_badge_classes(role)

        mobile_staff_actions = div(
            div(
                div(
                    p(full_name, class_="text-xs font-bold text-[#14231B] truncate m-0"),
                    p(email, class_="text-[11px] text-[#65736A] truncate m-0"),
                    class_="min-w-0",
                ),
                span(
                    role,
                    class_=f"shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide {badge_cls}",
                ),
                class_="flex items-center justify-between gap-2 px-1 pb-1",
            ),
            (
                a(
                    icons.layout_dashboard(14),
                    span("Operations Console"),
                    href="/dashboard",
                    class_="w-full inline-flex items-center justify-center gap-2 h-10 px-4 rounded-full text-xs font-semibold text-white bg-[#14532D] hover:bg-[#0F3F22] transition-colors",
                )
                if is_staff
                else None
            ),
            _render_sign_out_form(
                active_path,
                "w-full inline-flex items-center justify-center gap-2 h-10 px-4 rounded-full text-xs font-semibold text-[#C84F49] border border-[#FADAD7] bg-[#FFF5F4] hover:bg-[#FEE8E6] transition-colors",
            ),
            class_="md:hidden mt-2 pt-3 border-t border-[#E6ECE6] space-y-2",
        )

        desktop_account_control: Node = div(
            button(
                initials,
                type="button",
                id="ssr-avatar-toggle",
                aria_label="Account menu",
                aria_expanded="false",
                class_="h-10 w-10 rounded-full bg-[#14532D] text-white text-xs font-bold flex items-center justify-center shadow-sm ring-2 ring-[#14532D]/15 hover:bg-[#0F3F22] transition-colors",
            ),
            div(
                div(
                    div(
                        div(
                            p(full_name, class_="text-sm font-bold text-[#202A25] truncate m-0"),
                            p(email, class_="text-xs text-[#65736A] truncate m-0"),
                            class_="min-w-0",
                        ),
                        span(
                            role,
                            class_=f"shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide {badge_cls}",
                        ),
                        class_="flex items-start justify-between gap-2 border-b border-[#EFF2EF] pb-3",
                    ),
                    div(
                        (
                            a(
                                icons.layout_dashboard(14),
                                span("Operations Console"),
                                href="/dashboard",
                                class_="flex items-center gap-2 w-full rounded-xl px-3 py-2 text-xs font-semibold text-[#14532D] bg-[#F2F7F3] hover:bg-[#E4EFE6] transition-colors",
                            )
                            if is_staff
                            else None
                        ),
                        _render_sign_out_form(
                            active_path,
                            "flex items-center gap-2 w-full rounded-xl px-3 py-2 text-xs font-semibold text-[#C84F49] hover:bg-[#FFF0EE] transition-colors text-left",
                        ),
                        class_="space-y-1.5",
                    ),
                    class_="w-64 rounded-2xl border border-[#DCE5DC] bg-white p-4 shadow-xl space-y-3 text-left",
                ),
                class_="avatar-dropdown-panel absolute right-0 top-full pt-2 z-50",
            ),
            id="ssr-avatar-menu",
            class_="avatar-menu-container relative hidden md:inline-flex items-center",
        )
    else:
        mobile_staff_actions = div(
            a(
                "Sign In",
                href="/login",
                class_="w-full inline-flex items-center justify-center h-10 px-4 rounded-full text-xs font-semibold text-[#14532D] border border-[#C8D8CE] bg-[#F5F9F6] hover:bg-[#EAF3ED] transition-colors",
            ),
            class_="md:hidden mt-2 pt-3 border-t border-[#E6ECE6] space-y-2",
        )
        desktop_account_control = a(
            "Sign In",
            href="/login",
            class_="hidden md:inline-flex items-center justify-center h-10 px-4 rounded-full text-xs font-semibold text-[#202A25] border border-[#DCE5DC] bg-white hover:bg-[#F2F7F3] transition-colors whitespace-nowrap shrink-0",
        )

    header_cls = "site-header header-docked" if docked else "site-header"
    return div(
        header(
            div(
                div(render_brand_logo(False), class_="shrink-0 flex items-center whitespace-nowrap"),
                div(
                    nav(
                        *nav_items,
                        mobile_staff_actions,
                        id="primary-nav",
                        class_="site-nav",
                        aria_label="Primary navigation",
                    ),
                    div(
                        desktop_account_control,
                        a(
                            "Find a Bin",
                            href="/find-bin",
                            class_="inline-flex items-center justify-center h-10 px-4 text-xs sm:px-5 sm:text-xs rounded-full font-semibold bg-[#14532D] text-white hover:bg-[#0F3F22] transition-colors shadow-sm whitespace-nowrap shrink-0",
                        ),
                        button(
                            icons.menu_icon(18),
                            type="button",
                            id="mobile-menu-toggle",
                            aria_label="Toggle menu",
                            aria_expanded="false",
                            class_="h-10 w-10 inline-flex md:hidden items-center justify-center rounded-full border border-[#DCE5DC] bg-white text-[#14532D] shrink-0",
                        ),
                        class_="header-actions flex items-center gap-2.5 shrink-0 whitespace-nowrap",
                    ),
                    class_="flex items-center gap-4 lg:gap-7 shrink-0 whitespace-nowrap",
                ),
                class_="site-header-inner flex items-center justify-between w-full px-4 sm:px-6 lg:px-10 gap-4",
            ),
            id="site-header",
            class_=header_cls,
        ),
        id="site-header-wrapper",
        class_="site-header-wrapper z-50",
    )


def render_public_footer() -> Node:
    return footer(
        div(
            div(
                render_brand_logo(reversed_theme=True),
                p("Smarter Sorting. Better Choices."),
                class_="site-footer-brand",
            ),
            div(
                strong("SortSense Campus Platform"),
                span(
                    "Real-time station monitoring and environmental intelligence "
                    "for campus waste reduction."
                ),
                class_="footer-note",
            ),
            div(
                a("Find a Bin", href="/find-bin"),
                a("Sorting Guide", href="/sorting-guide"),
                a("Staff Access", href="/login"),
                class_="footer-links",
            ),
            class_="site-footer-inner",
        ),
        class_="site-footer",
    )


def render_page_shell(
    *,
    page_title: str,
    description: str,
    active_path: str,
    content: ChildType,
    current_user: Optional[Dict[str, Any]] = None,
    include_leaflet: bool = False,
    docked_header: bool = False,
    body_class: str = "min-h-screen w-full flex flex-col bg-[#F7F8F4] text-[#202A25] overflow-x-clip",
    extra_scripts: Optional[str] = None,
) -> str:
    """Wrap page content in the complete SortSense HTML5 document."""
    head_children = [
        meta(charset="utf-8"),
        meta(name="viewport", content="width=device-width, initial-scale=1.0"),
        title(page_title),
        meta(name="description", content=description),
        link(rel="icon", href="/icon.svg", type="image/svg+xml"),
        link(rel="preconnect", href="https://cdn.tailwindcss.com"),
        link(rel="preconnect", href="https://unpkg.com"),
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
        script(src="https://unpkg.com/htmx.org@2.0.4", defer=True),
        style(SHARED_SSR_CSS),
    ]

    if include_leaflet:
        head_children.extend(
            [
                link(
                    rel="stylesheet",
                    href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css",
                ),
                script(src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"),
            ]
        )

    body_children = [
        render_public_header(
            active_path=active_path,
            current_user=current_user,
            docked=docked_header,
        ),
        content,
        render_public_footer(),
        script(HEADER_SCROLL_AND_MENU_JS),
    ]
    if extra_scripts:
        body_children.append(script(extra_scripts))

    return html_doc(
        head(*head_children),
        body(*body_children, class_=body_class),
    )
