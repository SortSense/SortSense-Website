"""
Tests for SortSense Pure-Python Server-Side Rendered (SSR) Pages, HTMX Fragments,
XSS-Safe HTML Builder, Demo Removal, and Local Dev Frontend Redirects.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api.db import db
from api.index import app
from api.ui.html import a, button, div, el, fragment, html_doc, input_el, raw

client = TestClient(app)


@pytest.fixture(autouse=True)
def _enable_fixtures():
    prev = db.use_fixtures
    db.use_fixtures = True
    if not db.stations:
        db._seed_default_stations()
    try:
        yield
    finally:
        db.use_fixtures = prev


class TestHtmlBuilderPrimitives:
    def test_escapes_text_and_attributes_against_xss(self):
        node = div('<script>alert("xss")</script>', title='a"b<c>', class_="box")
        rendered = node.render()
        assert "<script>" not in rendered
        assert "&lt;script&gt;" in rendered
        assert 'title="a&quot;b&lt;c&gt;"' in rendered
        assert 'class="box"' in rendered

    def test_void_elements_boolean_and_htmx_attrs(self):
        field = input_el(
            type="search",
            name="query",
            disabled=True,
            hidden=False,
            hx_get="/ssr/sorting-guide/cards",
            hx_swap="outerHTML",
        )
        rendered = field.render()
        assert rendered.startswith("<input ")
        assert rendered.endswith(">")
        assert "</input>" not in rendered
        assert " disabled" in rendered
        assert "hidden" not in rendered
        assert 'hx-get="/ssr/sorting-guide/cards"' in rendered
        assert 'hx-swap="outerHTML"' in rendered

    def test_raw_fragment_and_doctype(self):
        doc = html_doc(fragment(el("body", raw("<svg></svg>"), a("Go", href="/find-bin"), button("Ok"))))
        assert doc.startswith('<!DOCTYPE html><html lang="en">')
        assert "<svg></svg>" in doc


class TestHomeSsrAndContentNegotiation:
    def test_root_returns_json_for_api_clients(self):
        res = client.get("/", headers={"Accept": "application/json"})
        assert res.status_code == 200
        assert res.json()["service"] == "SortSense Cloud API"

        res_default = client.get("/")
        assert res_default.status_code == 200
        assert res_default.json()["status"] == "running"

    def test_api_root_always_returns_json_even_for_browser_accept(self):
        res = client.get("/api/", headers={"Accept": "text/html,application/xhtml+xml"})
        assert res.status_code == 200
        assert res.json()["service"] == "SortSense Cloud API"

    def test_root_returns_html_homepage_without_demo_links(self):
        res = client.get(
            "/",
            headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
        )
        assert res.status_code == 200
        assert "text/html" in res.headers["content-type"]
        html = res.text
        assert "<!DOCTYPE html>" in html
        assert "Every waste" in html
        assert 'href="/find-bin"' in html
        assert 'href="/login"' in html
        assert 'href="/sorting-guide"' in html
        assert 'href="/demo"' not in html
        assert "Pitch Demo" not in html
        assert "/ssr/home/walkthrough" in html
        assert "/ssr/home/category" in html

    def test_demo_route_removed(self):
        assert client.get("/demo").status_code == 404
        assert client.get("/api/demo/stations").status_code == 404

    def test_home_walkthrough_and_category_htmx_fragments(self):
        for step_id, marker in [
            ("scan", "AI Vision Scanner"),
            ("guide", "Wall-Mounted Indicator Cues"),
            ("locate", "LIVE STATION PREVIEW"),
            ("invalid-fallback", "AI Vision Scanner"),
        ]:
            res = client.get("/ssr/home/walkthrough", params={"step": step_id})
            assert res.status_code == 200
            assert marker in res.text

        for cat_slug, label in [
            ("plastic", "Plastic"),
            ("paper", "Paper"),
            ("metal", "Metal"),
            ("general", "General waste"),
        ]:
            res = client.get("/ssr/home/category", params={"cat": cat_slug})
            assert res.status_code == 200
            assert label in res.text
            assert f"/sorting-guide?category={cat_slug}" in res.text


class TestSortingGuideSsr:
    def test_sorting_guide_page_and_htmx_search(self):
        res = client.get("/sorting-guide")
        assert res.status_code == 200
        assert "Campus Sorting Reference" in res.text
        assert "Plastic" in res.text
        assert "General waste" in res.text
        assert 'href="/demo"' not in res.text

        res_filtered = client.get("/ssr/sorting-guide/cards", params={"category": "paper"})
        assert res_filtered.status_code == 200
        assert "Find Paper bin" in res_filtered.text
        assert "Find Metal bin" not in res_filtered.text

        res_search = client.get("/ssr/sorting-guide/cards", params={"query": "cardboard"})
        assert res_search.status_code == 200
        assert "Flattened cardboard" in res_search.text

        res_empty = client.get("/ssr/sorting-guide/cards", params={"query": "<script>nope</script>"})
        assert res_empty.status_code == 200
        assert "No matching guidance found" in res_empty.text
        assert "<script>nope</script>" not in res_empty.text


class TestStationDetailSsr:
    def test_existing_station_renders_live_detail_and_fragment(self):
        live = db.get_live_status()
        assert len(live.stations) >= 1
        sid = live.stations[0].station_id

        res = client.get(f"/stations/{sid}")
        assert res.status_code == 200
        assert "text/html" in res.headers["content-type"]
        assert sid in res.text
        assert f"/ssr/stations/{sid}/compartments" in res.text
        assert 'hx-trigger="every 5s"' in res.text

        frag = client.get(f"/ssr/stations/{sid}/compartments")
        assert frag.status_code == 200
        assert "Bins at this station" in frag.text

    def test_unknown_station_returns_404_page(self):
        res = client.get("/stations/DOES-NOT-EXIST-999")
        assert res.status_code == 404
        assert "Station not found" in res.text

        frag = client.get("/ssr/stations/DOES-NOT-EXIST-999/compartments")
        assert frag.status_code == 404

    def test_disconnected_db_renders_graceful_error_state(self):
        prev_fixtures = db.use_fixtures
        prev_client = db.client
        db.use_fixtures = False
        db.client = None
        try:
            res = client.get("/stations/ST-001")
            assert res.status_code == 200
            assert "Telemetry service unavailable" in res.text

            frag = client.get("/ssr/stations/ST-001/compartments")
            assert frag.status_code == 200
            assert "temporarily unavailable" in frag.text
        finally:
            db.use_fixtures = prev_fixtures
            db.client = prev_client


class TestPurePythonLoginFindBinAndDashboard:
    def test_find_bin_renders_pure_python_leaflet_and_google_maps_directions(self):
        res = client.get("/find-bin?category=plastic&q=Delta", headers={"Accept": "text/html"})
        assert res.status_code == 200
        assert "text/html" in res.headers["content-type"]
        html = res.text
        assert "campus-locator-map" in html
        assert "leaflet" in html.lower()
        assert "https://www.google.com/maps/dir/?api=1&destination=" in html
        assert "travelmode=driving" in html
        assert "destination_place_id" in html
        assert "openstreetmap.org/directions" not in html
        assert "locator-initial-data" in html
        # FIX 1 & FIX 4: global scroll-transitioning navbar (identical to Home) + two-row filter bar + scrollable list
        assert 'class="site-header"' in html
        assert "site-header header-docked" not in html
        assert "site-header-inner flex items-center justify-between w-full px-4 sm:px-6 lg:px-10" in html
        assert "site-header-wrapper z-50" in html
        assert "window.scrollY > 24" in html
        assert 'id="locator-filter-bar"' in html
        assert 'id="locator-filter-row-1"' in html
        assert 'id="locator-filter-row-2"' in html
        assert "lg:max-w-md" in html
        assert "pl-10 pr-4" in html
        # Mobile Find a Bin polish: single-row scrollable waste-stream pills, Map/List toggle, pin summary sheet, unclipped list
        assert "mobile-h-scroll flex flex-nowrap sm:flex-wrap items-center justify-start gap-2 pb-1 -mx-1 px-1 overflow-x-auto scrollbar-none" in html
        assert "whitespace-nowrap shrink-0" in html
        assert 'id="locator-mobile-toggle"' in html
        assert 'data-mobile-view="map"' in html
        assert 'data-mobile-view="list"' in html
        assert 'id="locator-mobile-list-count"' in html
        assert 'id="locator-mobile-pin-sheet"' in html
        assert "h-[65vh]" in html
        assert "max-h-[560px] lg:max-h-none overflow-y-auto space-y-3 pt-1 pb-6" in html
        assert "h-10 bg-gradient-to-t from-[#f8f9f5] to-transparent" in html
        assert "pt-5 sm:pt-7 pb-6 sm:pb-8" in html
        assert "lg:h-[calc(100vh-285px)]" in html
        assert "pointer-events-none" in html
        assert "relative z-0 isolate" in html
        # Custom minimal scrollbar + hidden-scrollbar utility + custom select chevron
        assert "scrollbar-none" in html
        assert "ss-select appearance-none" in html
        assert "pr-10" in html

    def test_login_page_and_sign_in_flow(self):
        fresh = TestClient(app)
        page = fresh.get("/login", headers={"Accept": "text/html"})
        assert page.status_code == 200
        assert "Staff Portal Sign In" in page.text
        assert 'action="/ssr/auth/sign-in"' in page.text

        # Bad credentials -> 401 with inline error alert
        bad = fresh.post(
            "/ssr/auth/sign-in",
            content="email=admin@campus.edu&password=wrong-password&next=/dashboard",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            follow_redirects=False,
        )
        assert bad.status_code == 401
        assert "Invalid email or password" in bad.text

        # Valid sign-in -> sets HttpOnly cookie and redirects 303 to /dashboard
        ok = fresh.post(
            "/ssr/auth/sign-in",
            content="email=admin@campus.edu&password=secret123&next=/dashboard",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            follow_redirects=False,
        )
        assert ok.status_code == 303
        assert ok.headers["location"] == "/dashboard"
        set_cookies = "\n".join(ok.headers.get_list("set-cookie"))
        assert "-auth-token=" in set_cookies
        assert "HttpOnly" in set_cookies

        # Open redirect blocked -> falls back to /dashboard
        evil = TestClient(app).post(
            "/ssr/auth/sign-in",
            content="email=admin@campus.edu&password=secret123&next=https://evil.example/steal",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            follow_redirects=False,
        )
        assert evil.status_code == 303
        assert evil.headers["location"] == "/dashboard"

    def test_dashboard_auth_gating_admin_janitor_and_non_staff(self):
        from api.services.session import encode_supabase_cookie_value

        # Unauthenticated redirects to /login
        unauth = TestClient(app).get("/dashboard", follow_redirects=False)
        assert unauth.status_code == 303
        assert unauth.headers["location"] == "/login"

        # Authenticated ADMIN sees all 6 tabs
        admin_cookie = encode_supabase_cookie_value(
            {
                "access_token": "fixture-admin-token",
                "role": "ADMIN",
                "email": "admin@campus.edu",
                "full_name": "Admin Demo",
                "user_id": "admin-001",
            }
        )
        admin_client = TestClient(app, cookies={"sb-proj-auth-token": admin_cookie})
        # Authenticated ADMIN sees all 6 tabs + restored Fleet, Inspector, Hierarchy Registry, and Diagnostics
        dash_admin = admin_client.get("/dashboard")
        assert dash_admin.status_code == 200
        assert "Operations Console" in dash_admin.text
        assert "Live Campus Telemetry" not in dash_admin.text
        assert "All Stations (0)" in dash_admin.text
        assert "Station Management" in dash_admin.text
        assert "Station &amp; Hierarchy Registry" in dash_admin.text
        assert "Campus Station Fleet" in dash_admin.text
        assert "Normal (&lt;60%)" in dash_admin.text or "Normal (<60%)" in dash_admin.text
        assert "Warning (60–84%)" in dash_admin.text
        assert "Critical (≥85%)" in dash_admin.text
        assert "Compartment Fill Gauges" in dash_admin.text
        assert "Max Fill:" in dash_admin.text
        assert "Station GPS Provisioning" in dash_admin.text
        assert "/api/bins/provision" in dash_admin.text
        assert "Hardware Controllers &amp; Sensor Telemetry" in dash_admin.text
        assert "/api/admin/telemetry/simulate" in dash_admin.text
        assert "Floors → Disposal Areas → Bins" in dash_admin.text
        assert "Staff Areas" in dash_admin.text
        assert "Analytics" in dash_admin.text
        assert "Disposal History" in dash_admin.text
        # FIX 2: compact grouped searchable overview station switcher (replaces wrapped pill wall)
        assert "site-header header-docked" in dash_admin.text
        assert "ov-station-switcher" in dash_admin.text
        assert "ov-station-search" in dash_admin.text
        assert "ov-station-prev" in dash_admin.text
        assert "ov-station-next" in dash_admin.text
        assert "Academic & Shared" in dash_admin.text
        assert "Dormitories" in dash_admin.text
        assert "Test / Other" in dash_admin.text
        assert "stationPills" not in dash_admin.text
        # FIX 3: compact scrollable Station & Hierarchy Registry with sticky header & search/filters
        assert 'id="reg-search"' in dash_admin.text
        assert "data-reg-filter" in dash_admin.text
        assert "max-h-[420px] overflow-y-auto overflow-x-auto" in dash_admin.text
        assert "sticky top-0 z-10 bg-white" in dash_admin.text
        assert "h-9 w-12 rounded-lg" in dash_admin.text
        assert "truncate max-w-[250px]" in dash_admin.text
        assert "text-[11px] font-semibold text-[#176B45] whitespace-nowrap shrink-0" in dash_admin.text
        # Equal-height Fleet & Inspector, 2-col fleet grid, dynamic DB bins, equal-height Analytics
        assert "lg:grid-cols-[1.35fr_1fr] gap-5 items-stretch" in dash_admin.text
        assert "lg:h-[620px]" in dash_admin.text
        assert "grid-cols-1 sm:grid-cols-2 gap-3 pb-2" in dash_admin.text
        assert "getStationCompartments(" in dash_admin.text
        assert "Reset all 4 compartments at once:" not in dash_admin.text
        assert "min-w-0 h-full flex flex-col bg-white rounded-2xl border border-[#E5EAE4] p-4 sm:p-5 gap-4" in dash_admin.text
        assert "pt-3.5 border-t border-[#EFF3EE] space-y-2" in dash_admin.text
        assert "max-h-[400px] overflow-y-auto overflow-x-auto" in dash_admin.text
        assert 'id="hw-search"' in dash_admin.text
        assert "data-hw-filter" in dash_admin.text
        assert 'id="jan-stations-scroll"' in dash_admin.text
        assert 'id="jan-station-search"' in dash_admin.text
        assert "max-h-[450px] overflow-y-auto overflow-x-auto pb-3" in dash_admin.text
        # Mobile UI polish: single-row header controls, single-line scrollable tabs & filter strips,
        # compact mobile card views alongside desktop tables, and left-aligned sticky Mistake Matrix
        assert "flex flex-nowrap items-center gap-2 w-full lg:w-auto lg:shrink-0 min-w-0" in dash_admin.text
        assert '<span class="hidden sm:inline">Refresh</span>' in dash_admin.text
        assert "mobile-h-scroll flex flex-nowrap md:flex-wrap items-center justify-start gap-2 pt-3 pb-1 -mx-1 px-1 border-t border-[#EFF3EE] overflow-x-auto scrollbar-none" in dash_admin.text
        assert 'id="reg-mobile-list"' in dash_admin.text
        assert 'id="hw-mobile-list"' in dash_admin.text
        assert 'id="disposal-mobile-list"' in dash_admin.text
        assert 'data-scroll-key="analytics-audit-mobile"' in dash_admin.text
        assert "block md:hidden" in dash_admin.text
        assert "table-scroll-container hidden md:block w-full" in dash_admin.text
        assert "table-scroll-container block w-full overflow-x-auto text-left pb-2" in dash_admin.text
        assert "sticky left-0 z-10 bg-white" in dash_admin.text
        assert "Pred ↓ / Bin →" in dash_admin.text
        assert "mobile-h-scroll flex flex-nowrap sm:flex-wrap items-center justify-start gap-1.5 overflow-x-auto scrollbar-none" in dash_admin.text
        assert 'id="dash-content-root" class="w-full min-w-0 max-w-full"' in dash_admin.text
        # Delete Station action & safety confirmation modal
        assert 'id="station-delete-modal"' in dash_admin.text
        assert "data-delete-station=" in dash_admin.text
        assert "Delete Permanently" in dash_admin.text
        assert "Force Delete Everything" in dash_admin.text
        assert "Deactivate Instead" in dash_admin.text
        # Custom select styling across header and all dynamic dropdowns
        assert "ss-select appearance-none" in dash_admin.text
        assert "wrapSelect(" in dash_admin.text
        assert "chevron_down" in dash_admin.text
        # Scroll-position preservation & in-place live updates (no auto-scroll-to-top)
        assert 'data-scroll-key="reg-table"' in dash_admin.text
        assert 'data-scroll-key="fleet-grid"' in dash_admin.text
        assert 'data-scroll-key="hw-table"' in dash_admin.text
        assert "updateStationManagementLiveInPlace()" in dash_admin.text
        assert "captureScrollPositions(" in dash_admin.text
        assert "restoreScrollPositions(" in dash_admin.text
        # Create/Edit Station modal live GPS auto-fill & draggable Leaflet mini-map pin picker
        assert "leaflet" in dash_admin.text.lower()
        assert 'id="st-f-gps-btn"' in dash_admin.text
        assert "Use Current GPS" in dash_admin.text
        assert "enableHighAccuracy: true, timeout: 10000" in dash_admin.text
        assert 'id="st-f-map-picker"' in dash_admin.text
        assert "draggable: true" in dash_admin.text

        # Already-signed-in staff visiting /login redirects straight to /dashboard
        login_redir = admin_client.get("/login", follow_redirects=False)
        assert login_redir.status_code == 303
        assert login_redir.headers["location"] == "/dashboard"

        # Authenticated JANITOR sees Overview & Priority Queue only (no admin tabs)
        janitor_cookie = encode_supabase_cookie_value(
            {
                "access_token": "fixture-janitor-token",
                "role": "JANITOR",
                "email": "janitor@campus.edu",
                "full_name": "Campus Janitor",
                "user_id": "janitor-001",
            }
        )
        janitor_client = TestClient(app, cookies={"sb-proj-auth-token": janitor_cookie})
        dash_jan = janitor_client.get("/dashboard")
        assert dash_jan.status_code == 200
        assert "Priority Queue" in dash_jan.text
        assert 'data-dash-tab="staff-areas"' not in dash_jan.text
        assert 'data-dash-tab="stations"' not in dash_jan.text
        assert 'data-dash-tab="analytics"' not in dash_jan.text
        assert 'data-dash-tab="disposal-history"' not in dash_jan.text
        assert "AI Events Logged" not in dash_admin.text
        assert "Sensor Health" not in dash_admin.text
        assert "Field dispatch view" not in dash_jan.text

        # Authenticated non-staff USER sees 403 Access Denied
        user_cookie = encode_supabase_cookie_value(
            {
                "access_token": "fixture-user-token",
                "role": "USER",
                "email": "student@campus.edu",
                "full_name": "Campus Student",
                "user_id": "student-001",
            }
        )
        user_client = TestClient(app, cookies={"sb-proj-auth-token": user_cookie})
        denied = user_client.get("/dashboard")
        assert denied.status_code == 403
        assert "Access Denied" in denied.text

    def test_cookie_authenticated_api_endpoints_work_without_bearer_header(self, monkeypatch):
        from api.services.session import encode_supabase_cookie_value

        captured_tokens = []

        def _fake_auth_context(token: str, allowed_roles=("ADMIN", "JANITOR")):
            captured_tokens.append(token)
            return "mock-user-client", {"user_id": "admin-001", "role": "ADMIN"}

        monkeypatch.setattr(db, "use_fixtures", False)
        monkeypatch.setattr(db, "authenticate_staff_context", _fake_auth_context)
        monkeypatch.setattr(
            db,
            "get_staff_scoped_live_status",
            lambda **kw: {
                "stations": [],
                "total_active_stations": 0,
                "total_waste_categories": 4,
                "work_area": {"role": "ADMIN", "mode": "all_stations", "label": "All Stations"},
            },
        )
        monkeypatch.setattr(db, "get_events_for_analytics", lambda **kw: [])

        cookie_val = encode_supabase_cookie_value({"access_token": "cookie-jwt-999"})
        c = TestClient(app, cookies={"sb-proj-auth-token": cookie_val})

        r_st = c.get("/api/dashboard/staff-stations")
        assert r_st.status_code == 200
        r_beh = c.get("/api/dashboard/analytics/behavior?range=today")
        assert r_beh.status_code == 200
        assert captured_tokens == ["cookie-jwt-999", "cookie-jwt-999"]

        # Without cookie or Bearer -> 401
        r_unauth = TestClient(app).get("/api/dashboard/staff-stations")
        assert r_unauth.status_code == 401

    def test_admin_station_photo_upload_and_static_assets(self):
        # Valid PNG upload in fixture mode
        res = client.post(
            "/api/admin/stations/photo?station_code=ST-001",
            content=b"\x89PNG\r\n\x1a\nfake-png-bytes",
            headers={"Content-Type": "image/png"},
        )
        assert res.status_code == 201
        body = res.json()
        assert "public_url" in body and "storage_path" in body

        # Unsupported content type rejected
        bad = client.post(
            "/api/admin/stations/photo?station_code=ST-001",
            content=b"not-an-image",
            headers={"Content-Type": "text/plain"},
        )
        assert bad.status_code == 400

        # Static favicon & images served cleanly by FastAPI
        icon = client.get("/icon.svg")
        assert icon.status_code == 200
        assert "image/svg+xml" in icon.headers["content-type"]

        img = client.get("/images/campus-station-placeholder.svg")
        assert img.status_code == 200

        traversal = client.get("/images/../../api/index.py")
        assert traversal.status_code == 404


class TestSupabaseSessionAvatarOnSsrPages:
    def _encode_b64_cookie(self, payload: dict) -> str:
        import base64
        import json

        raw_json = json.dumps(payload).encode("utf-8")
        encoded = base64.urlsafe_b64encode(raw_json).decode("ascii").rstrip("=")
        return f"base64-{encoded}"

    def test_extracts_single_and_chunked_base64_supabase_cookies(self):
        from api.services.session import extract_supabase_session_from_cookies, get_initials

        assert get_initials("Admin Demo", "admin@nthu.edu.tw") == "AD"
        assert get_initials(None, "janitor@nthu.edu.tw") == "JA"

        cookie_val = self._encode_b64_cookie({"access_token": "tok-123", "refresh_token": "ref-456"})
        single = extract_supabase_session_from_cookies({"sb-demo-auth-token": cookie_val})
        assert single is not None and single["access_token"] == "tok-123"

        mid = len(cookie_val) // 2
        chunked = extract_supabase_session_from_cookies(
            {
                "sb-demo-auth-token.0": cookie_val[:mid],
                "sb-demo-auth-token.1": cookie_val[mid:],
            }
        )
        assert chunked is not None and chunked["access_token"] == "tok-123"

    def test_authenticated_admin_sees_profile_avatar_not_sign_in_on_home_and_guide(self, monkeypatch):
        from types import SimpleNamespace

        class _FakeQuery:
            def select(self, *_a, **_kw): return self
            def eq(self, *_a, **_kw): return self
            def single(self): return self
            def execute(self):
                return SimpleNamespace(
                    data={"full_name": "Admin Demo", "role": "ADMIN", "is_active": True}
                )

        class _FakeUserClient:
            def table(self, _name): return _FakeQuery()

        class _FakeAuth:
            def get_user(self, jwt: str):
                assert jwt == "valid-jwt-token"
                return SimpleNamespace(
                    user=SimpleNamespace(id="uid-1", email="admin@campus.edu")
                )

        fake_db_client = SimpleNamespace(auth=_FakeAuth())
        monkeypatch.setattr(db, "client", fake_db_client)
        monkeypatch.setattr(db, "_create_user_client", lambda _tok: _FakeUserClient())

        cookie_val = self._encode_b64_cookie({"access_token": "valid-jwt-token"})
        headers = {"Accept": "text/html"}
        authed_client = TestClient(app, cookies={"sb-proj-auth-token": cookie_val})

        home = authed_client.get("/", headers=headers)
        assert home.status_code == 200
        assert home.headers.get("cache-control") == "private, no-store"
        assert ">AD<" in home.text
        assert "Operations Console" in home.text
        assert "Admin Demo" in home.text
        assert "/ssr/auth/sign-out" in home.text
        assert 'href="/login"' not in home.text.split("<footer")[0]

        guide = authed_client.get("/sorting-guide", headers=headers)
        assert guide.status_code == 200
        assert ">AD<" in guide.text
        assert "Operations Console" in guide.text
        assert 'href="/login"' not in guide.text.split("<footer")[0]

        station = authed_client.get("/stations/ST-001", headers=headers)
        assert station.status_code == 200
        assert ">AD<" in station.text
        assert "Operations Console" in station.text
        assert 'href="/login"' not in station.text.split("<footer")[0]

    def test_ssr_sign_out_clears_auth_cookies_and_blocks_open_redirect(self):
        authed_client = TestClient(
            app,
            cookies={"sb-proj-auth-token.0": "a", "sb-proj-auth-token.1": "b"},
        )
        res = authed_client.post(
            "/ssr/auth/sign-out",
            content="next=/sorting-guide",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        assert res.headers["location"] == "/sorting-guide"
        set_cookies = "\n".join(res.headers.get_list("set-cookie"))
        assert "sb-proj-auth-token.0=" in set_cookies
        assert "sb-proj-auth-token.1=" in set_cookies

        res_evil = client.post(
            "/ssr/auth/sign-out",
            content="next=https://evil.example/phish",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            follow_redirects=False,
        )
        assert res_evil.status_code == 303
        assert res_evil.headers["location"] == "/"


class TestWalkthroughGoogleMapsAndSql42804:
    def test_home_walkthrough_is_symmetrical_and_fixed_height_across_steps(self):
        for step in ("scan", "guide", "locate"):
            res = client.get(f"/ssr/home/walkthrough?step={step}")
            assert res.status_code == 200
            html = res.text
            assert "grid-cols-1 lg:grid-cols-2 items-stretch" in html
            assert "lg:h-[510px]" in html
            assert "pb-6 sm:pb-7" in html
            assert "flex flex-col justify-between gap-4 h-full lg:h-[510px]" in html
            assert "lg:col-span-5" not in html
            assert "lg:col-span-7" not in html
            assert f'id="panel-{step}"' in html

        guide_html = client.get("/ssr/home/walkthrough?step=guide").text
        assert "Simple Physical Cueing" in guide_html

    def test_home_full_viewport_hero_and_responsive_shell(self):
        res = client.get("/", headers={"Accept": "text/html"})
        assert res.status_code == 200
        html = res.text
        # FIX 1: full-bleed sections + flush full-viewport hero/stats bar
        assert "min-h-[calc(100svh-68px)] md:min-h-[calc(100svh-76px)] flex flex-col justify-between" in html
        assert "renew-stat-band w-full bg-[#0F4C35]" in html
        assert "overflow-x: clip;" in html
        # FIX 3: responsive typography, hamburger menu, and mobile-safe layout
        assert "text-3xl sm:text-4xl lg:text-5xl" in html
        assert 'id="mobile-menu-toggle"' in html
        assert 'id="primary-nav"' in html
        assert "overflow-x-clip" in html
        assert 'content="width=device-width, initial-scale=1.0"' in html
        # Global custom minimal scrollbar + .scrollbar-none + .ss-select + tightened pill navbar + no telemetry badge
        assert "scrollbar-width: thin;" in html
        assert "*::-webkit-scrollbar-button" in html
        assert ".scrollbar-none" in html
        assert ".ss-select" in html
        assert "site-header-inner flex items-center justify-between w-full px-4 sm:px-6 lg:px-10" in html
        assert "left: 50%; transform: translateX(-50%)" not in html
        assert ".site-header.is-scrolled .site-header-inner" in html
        assert "padding-right: 0.5rem;" in html
        assert "Live Campus Telemetry" not in html
        assert 'id="hero-station-carousel"' in html

    def test_hero_carousel_rotates_only_stations_with_photos(self):
        from api.ui.pages_home import build_hero_carousel_slides, render_home_page

        sample_stations = [
            {"station_id": "ST-NO-IMG", "name": "No Photo Dorm", "latitude": 24.79, "longitude": 120.99, "is_online": True, "image_url": None},
            {"station_id": "ST-A", "name": "Alpha Hall", "latitude": 24.795, "longitude": 120.994, "is_online": True, "image_url": "https://cdn.example/a.jpg"},
            {"station_id": "ST-B", "name": "Beta Library", "latitude": 24.796, "longitude": 120.995, "is_online": True, "image_url": "https://cdn.example/b.jpg"},
        ]
        slides = build_hero_carousel_slides(sample_stations)
        assert [s["station_id"] for s in slides] == ["ST-A", "ST-B"]

        html_multi = render_home_page(stations=sample_stations, total_active_stations=3, total_waste_categories=6)
        assert 'id="hero-carousel-dots"' in html_multi
        assert 'data-hero-slide-img="0"' in html_multi
        assert 'data-hero-slide-img="1"' in html_multi
        assert "Live Campus Telemetry" not in html_multi

        # Single-photo station renders cleanly without dots or rotation timer
        html_single = render_home_page(stations=sample_stations[:2], total_active_stations=2, total_waste_categories=6)
        assert 'id="hero-carousel-dots"' not in html_single
        assert "https://cdn.example/a.jpg" in html_single

    def test_google_maps_directions_url_validation_fallback_and_place_id(self):
        from api.services.locator import build_google_maps_directions_url

        # Valid coordinates
        url = build_google_maps_directions_url(
            latitude=24.7956,
            longitude=120.9923,
            name="Delta Building 1F",
            address="NTHU Campus",
        )
        assert (
            url
            == "https://www.google.com/maps/dir/?api=1&destination=24.7956,120.9923&travelmode=driving"
        )

        # Valid coordinates + destination_place_id
        url_place = build_google_maps_directions_url(
            latitude=24.7956,
            longitude=120.9923,
            destination_place_id="ChIJ12345_abc",
        )
        assert (
            url_place
            == "https://www.google.com/maps/dir/?api=1&destination=24.7956,120.9923&travelmode=driving&destination_place_id=ChIJ12345_abc"
        )

        # Invalid/blank coordinates fall back to station name/address
        fallback = build_google_maps_directions_url(
            latitude=0.0,
            longitude=0.0,
            name="Delta Building 1F",
            address="NTHU Main Campus",
        )
        assert fallback is not None
        assert fallback.startswith("https://www.google.com/maps/dir/?api=1&destination=")
        assert "Delta%20Building%201F" in fallback
        assert "&travelmode=driving" in fallback

        # Out-of-range coordinates fall back to name
        out_of_range = build_google_maps_directions_url(
            latitude=120.0,
            longitude=120.99,
            name="Library",
        )
        assert (
            out_of_range
            == "https://www.google.com/maps/dir/?api=1&destination=Library&travelmode=driving"
        )

        # Completely blank returns None
        assert build_google_maps_directions_url() is None

        # Station detail SSR page uses Google Maps driving URL and never OpenStreetMap directions
        st_page = client.get("/stations/ST-001", headers={"Accept": "text/html"})
        assert st_page.status_code == 200
        assert "https://www.google.com/maps/dir/?api=1&amp;destination=" in st_page.text
        assert "travelmode=driving" in st_page.text
        assert 'rel="noopener noreferrer"' in st_page.text
        assert "openstreetmap.org/directions" not in st_page.text

    def test_janitor_sql_migrations_cast_varchar_arrays_to_text_arrays(self):
        from pathlib import Path

        for sql_path in (
            Path("supabase/migrations/20261225_campus_zones_and_janitor_areas.sql"),
            Path("supabase/migrations/20261225_fix_janitor_rpc_text_casts.sql"),
        ):
            sql = sql_path.read_text(encoding="utf-8")
            exec_sql = "\n".join(
                line for line in sql.splitlines() if not line.lstrip().startswith("--")
            )
            # 42804 fix preserved
            assert "ARRAY_AGG(s.station_code::TEXT ORDER BY s.station_code::TEXT)" in exec_sql
            assert "::TEXT[] AS assigned_station_codes" in exec_sql
            assert "ARRAY_AGG(s.station_code ORDER BY s.station_code)" not in exec_sql
            # 42702 fix: no ambiguous ON CONFLICT (user_id, station_id) and variable_conflict set
            assert "ON CONFLICT (user_id, station_id)" not in exec_sql
            assert "#variable_conflict use_column" in exec_sql
            assert "WHERE existing.user_id = p_janitor_user_id" in exec_sql
            assert "ORDER BY 5 DESC, 2 ASC" in exec_sql


