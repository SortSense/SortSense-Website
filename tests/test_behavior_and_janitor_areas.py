"""
Tests for SortSense Student-Behavior Analytics, Campus Zones,
and Janitor Work-Area Restrictions & Admin Assignment Endpoints.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Dict, List
import pytest
from fastapi.testclient import TestClient

from api.db import db
from api.index import app
from api.services.assignments import (
    filter_stations_for_staff,
    group_stations_by_zone,
    is_station_allowed_for_staff,
    normalize_campus_zone,
    resolve_janitor_work_area,
)
from api.services.reports import (
    compute_behavior_analytics,
    get_taipei_range_utc_bounds,
    render_behavior_analytics_csv,
)

client = TestClient(app)


class _StubQuery:
    def __init__(self, table_name: str, data_map: Dict[str, Any]):
        self._table = table_name
        self._data_map = data_map
        self._single = False

    def select(self, *_args, **_kwargs): return self
    def eq(self, *_args, **_kwargs): return self
    def gte(self, *_args, **_kwargs): return self
    def lt(self, *_args, **_kwargs): return self
    def order(self, *_args, **_kwargs): return self
    def limit(self, *_args, **_kwargs): return self
    def single(self):
        self._single = True
        return self

    def execute(self):
        val = self._data_map.get(self._table)
        if isinstance(val, Exception):
            raise val
        return SimpleNamespace(data=val)


class _StubSupabaseClient:
    def __init__(
        self,
        data_map: Dict[str, Any],
        rpc_map: Dict[str, Any] | None = None,
        user_id: str = "staff-uid-1",
        email: str = "staff@campus.edu",
    ):
        self._data_map = data_map
        self._rpc_map = rpc_map or {}
        self.rpc_calls: List[tuple[str, Dict[str, Any]]] = []
        self.auth = SimpleNamespace(
            get_user=lambda jwt=None: (
                SimpleNamespace(user=SimpleNamespace(id=user_id, email=email))
                if jwt == "valid-jwt"
                else (_ for _ in ()).throw(RuntimeError("Invalid JWT"))
            )
        )

    def table(self, name: str):
        return _StubQuery(name, self._data_map)

    def rpc(self, fn_name: str, params: Dict[str, Any]):
        self.rpc_calls.append((fn_name, params))
        handler = self._rpc_map.get(fn_name)
        if isinstance(handler, Exception):
            return SimpleNamespace(execute=lambda: (_ for _ in ()).throw(handler))
        if callable(handler):
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=handler(params)))
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=handler))


class TestStudentBehaviorAnalyticsService:
    def test_taipei_range_utc_bounds(self):
        # 2026-11-20 10:00 Taipei == 2026-11-20 02:00 UTC
        ref = datetime(2026, 11, 20, 2, 0, 0, tzinfo=timezone.utc)
        today_start, today_end = get_taipei_range_utc_bounds("today", now=ref)
        assert today_start == "2026-11-19T16:00:00Z"
        assert today_end == "2026-11-20T16:00:00Z"

        w_start, w_end = get_taipei_range_utc_bounds("7d", now=ref)
        assert w_start == "2026-11-13T16:00:00Z"
        assert w_end == "2026-11-20T16:00:00Z"

        m_start, m_end = get_taipei_range_utc_bounds("30d", now=ref)
        assert m_start == "2026-10-21T16:00:00Z"
        assert m_end == "2026-11-20T16:00:00Z"

        assert get_taipei_range_utc_bounds("all", now=ref) == (None, None)

    def test_behavior_metrics_confusion_matrix_and_clean_diversion(self):
        events = [
            # 2 correct plastic (12:15 & 12:30 Taipei == 04:15 & 04:30 UTC)
            {
                "event_id": "e1",
                "station_id": "ST-001",
                "waste_category": "plastic",
                "dropped_in_bin": "plastic",
                "confidence": 0.95,
                "timestamp": "2026-11-20T04:15:00Z",
            },
            {
                "event_id": "e2",
                "station_id": "ST-001",
                "waste_category": "plastic",
                "dropped_in_bin": "plastic",
                "confidence": 0.90,
                "timestamp": "2026-11-20T04:30:00Z",
            },
            # 2 paper mis-sorted into general (one high-conf mistake, one low-conf ambiguous)
            {
                "event_id": "e3",
                "station_id": "ST-001",
                "waste_category": "paper",
                "dropped_in_bin": "general",
                "confidence": 0.88,
                "timestamp": "2026-11-20T04:45:00Z",
            },
            {
                "event_id": "e4",
                "station_id": "ST-001",
                "waste_category": "paper",
                "dropped_in_bin": "general",
                "confidence": 0.62,
                "timestamp": "2026-11-20T07:10:00Z",
            },
            # 1 correct general
            {
                "event_id": "e5",
                "station_id": "ST-001",
                "waste_category": "general",
                "dropped_in_bin": "general",
                "confidence": 0.85,
                "timestamp": "2026-11-20T07:20:00Z",
            },
            # 1 drop at ST-002 to verify station_id filter
            {
                "event_id": "e6",
                "station_id": "ST-002",
                "waste_category": "metal",
                "dropped_in_bin": "plastic",
                "confidence": 0.92,
                "timestamp": "2026-11-20T08:00:00Z",
            },
        ]

        report = compute_behavior_analytics(events, time_range="7d", station_id="ST-001")
        assert report["time_range"] == "7d"
        assert report["station_id"] == "ST-001"
        assert report["total_drops"] == 5
        assert report["evaluated_drops"] == 5
        assert report["correct_sorts"] == 3
        assert report["incorrect_sorts"] == 2
        assert report["sorting_accuracy_pct"] == 60.0
        assert report["contamination_rate_pct"] == 40.0
        # Only the 2 correctly sorted plastic drops count as clean recyclables (not mis-sorted paper)
        assert report["clean_recyclables_count"] == 2
        assert report["clean_diversion_rate_pct"] == 40.0
        assert report["high_confidence_errors"] == 1
        assert report["low_confidence_drops"] == 1
        assert report["peak_hour_label"] == "12:00–13:00"
        assert report["peak_hour_count"] == 3

        assert report["confusion_matrix"]["plastic"]["plastic"] == 2
        assert report["confusion_matrix"]["paper"]["general"] == 2
        assert report["confusion_matrix"]["general"]["general"] == 1
        assert len(report["top_mistakes"]) == 1
        assert report["top_mistakes"][0]["predicted"] == "paper"
        assert report["top_mistakes"][0]["deposited"] == "general"
        assert report["top_mistakes"][0]["share_of_errors_pct"] == 100.0

        streams = {s["category"]: s for s in report["streams"]}
        assert streams["plastic"]["accuracy_pct"] == 100.0
        assert streams["paper"]["accuracy_pct"] == 0.0
        assert streams["metal"]["accuracy_pct"] is None

        csv_text = render_behavior_analytics_csv(report)
        assert "sorting_accuracy_pct,60.0,%" in csv_text
        assert "confusion_predicted\\deposited,plastic,paper,metal,general" in csv_text
        assert "paper,0,0,0,2" in csv_text


class TestJanitorWorkAreaPolicy:
    def _sample_stations(self):
        return [
            {"station_id": "ST-001", "name": "Delta Building 1F", "campus_zone": "ON_CAMPUS"},
            {"station_id": "ST-002", "name": "Main Library", "campus_zone": "ON_CAMPUS"},
            {"station_id": "EXT-001", "name": "Outside Campus Plaza", "campus_zone": "OFF_CAMPUS"},
        ]

    def test_zone_normalization_and_grouping(self):
        assert normalize_campus_zone(None) == "ON_CAMPUS"
        assert normalize_campus_zone("on-campus") == "ON_CAMPUS"
        assert normalize_campus_zone("off_campus") == "OFF_CAMPUS"
        assert normalize_campus_zone("outside campus") == "OFF_CAMPUS"

        grouped = group_stations_by_zone(self._sample_stations())
        assert [s["station_id"] for s in grouped["ON_CAMPUS"]] == ["ST-001", "ST-002"]
        assert [s["station_id"] for s in grouped["OFF_CAMPUS"]] == ["EXT-001"]

    def test_admin_unrestricted_janitor_default_blocks_off_campus_and_custom_scopes(self):
        stations = self._sample_stations()

        # ADMIN sees everything
        admin_area = resolve_janitor_work_area("ADMIN", stations, [])
        assert admin_area["assignment_mode"] == "ALL_STATIONS"
        assert admin_area["allowed_station_codes"] == ["ST-001", "ST-002", "EXT-001"]

        # Unassigned JANITOR falls back to ON_CAMPUS only and blocks OFF_CAMPUS
        default_janitor = resolve_janitor_work_area("JANITOR", stations, [])
        assert default_janitor["assignment_mode"] == "ON_CAMPUS_DEFAULT"
        assert default_janitor["allowed_station_codes"] == ["ST-001", "ST-002"]
        assert default_janitor["blocked_off_campus_count"] == 1
        allowed, reason = is_station_allowed_for_staff("JANITOR", stations[2], [])
        assert allowed is False
        assert "off-campus" in reason.lower()

        # Custom-assigned JANITOR sees ONLY their explicitly assigned stations (even if off-campus)
        custom_janitor = resolve_janitor_work_area("JANITOR", stations, ["ST-001", "EXT-001"])
        assert custom_janitor["assignment_mode"] == "CUSTOM"
        assert custom_janitor["allowed_station_codes"] == ["ST-001", "EXT-001"]
        filtered = filter_stations_for_staff("JANITOR", stations, ["ST-001", "EXT-001"])
        assert [s["station_id"] for s in filtered] == ["ST-001", "EXT-001"]

        allowed_st2, reason_st2 = is_station_allowed_for_staff(
            "JANITOR", stations[1], ["ST-001", "EXT-001"]
        )
        assert allowed_st2 is False
        assert "outside your assigned work area" in reason_st2.lower()


class TestBehaviorAndJanitorEndpoints:
    def test_analytics_computes_real_accuracy_when_bins_present(self, monkeypatch):
        monkeypatch.setattr(db, "use_fixtures", False)
        fake = _StubSupabaseClient(
            {
                "profiles": {"user_id": "staff-uid-1", "full_name": "Admin", "role": "ADMIN", "is_active": True},
                "waste_categories": [
                    {"category_id": "cat-pl", "category_name": "Plastic"},
                    {"category_id": "cat-pa", "category_name": "Paper"},
                ],
                "bins": [
                    {"bin_id": "b-pl", "category_id": "cat-pl", "stations": {"station_code": "ST-001"}, "waste_categories": {"category_name": "Plastic"}},
                    {"bin_id": "b-pa", "category_id": "cat-pa", "stations": {"station_code": "ST-001"}, "waste_categories": {"category_name": "Paper"}},
                ],
                "drop_events": [
                    {"event_id": "e1", "actual_bin_id": "b-pl", "classified_category_id": "cat-pl", "classification_confidence": 0.94, "classified_at": "2026-11-20T04:00:00Z"},
                    {"event_id": "e2", "actual_bin_id": "b-pa", "classified_category_id": "cat-pl", "classification_confidence": 0.89, "classified_at": "2026-11-20T04:10:00Z"},
                ],
            }
        )
        monkeypatch.setattr(db, "client", fake)
        monkeypatch.setattr(db, "_create_user_client", lambda _t: fake)

        res = client.get("/api/dashboard/analytics", headers={"Authorization": "Bearer valid-jwt"})
        assert res.status_code == 200
        assert res.json()["sorting_accuracy_pct"] == 50.0

        beh = client.get(
            "/api/dashboard/analytics/behavior?range=30d&station_id=ST-001",
            headers={"Authorization": "Bearer valid-jwt"},
        )
        assert beh.status_code == 200
        body = beh.json()
        assert body["sorting_accuracy_pct"] == 50.0
        assert body["contamination_rate_pct"] == 50.0
        assert body["confusion_matrix"]["plastic"]["paper"] == 1
        assert body["recent_events"][0]["is_correct_sort"] in (True, False)

        exp = client.get(
            "/api/dashboard/analytics/export?format=csv&range=30d&station_id=ST-001",
            headers={"Authorization": "Bearer valid-jwt"},
        )
        assert exp.status_code == 200
        assert "text/csv" in exp.headers["content-type"]
        assert "sorting_accuracy_pct,50.0,%" in exp.text

    def test_staff_stations_scoping_for_janitor_default_and_custom(self, monkeypatch):
        monkeypatch.setattr(db, "use_fixtures", False)
        stations_rows = [
            {
                "station_id": "u1",
                "station_code": "ST-001",
                "station_name": "Delta 1F",
                "campus_zone": "ON_CAMPUS",
                "is_active": True,
                "locations": {"location_name": "Main Campus", "latitude": 24.79, "longitude": 120.99, "is_active": True},
                "bins": [],
            },
            {
                "station_id": "u2",
                "station_code": "EXT-001",
                "station_name": "Outside Gate",
                "campus_zone": "OFF_CAMPUS",
                "is_active": True,
                "locations": {"location_name": "Off Campus", "latitude": 24.80, "longitude": 121.00, "is_active": True},
                "bins": [],
            },
        ]

        # 1. Unassigned JANITOR -> only ON_CAMPUS
        janitor_default = _StubSupabaseClient(
            data_map={
                "profiles": {"user_id": "jan-1", "full_name": "Jan A", "role": "JANITOR", "is_active": True},
                "stations": stations_rows,
            },
            rpc_map={
                "get_my_work_area": [
                    {"role": "JANITOR", "assignment_mode": "ON_CAMPUS_DEFAULT", "assigned_station_codes": []}
                ]
            },
            user_id="jan-1",
        )
        monkeypatch.setattr(db, "client", janitor_default)
        monkeypatch.setattr(db, "_create_user_client", lambda _t: janitor_default)

        r1 = client.get("/api/dashboard/staff-stations", headers={"Authorization": "Bearer valid-jwt"})
        assert r1.status_code == 200
        d1 = r1.json()
        assert [s["station_id"] for s in d1["stations"]] == ["ST-001"]
        assert d1["work_area"]["assignment_mode"] == "ON_CAMPUS_DEFAULT"
        assert d1["work_area"]["blocked_off_campus_count"] == 1

        # 2. Custom JANITOR assigned specifically to EXT-001 -> sees only EXT-001
        janitor_custom = _StubSupabaseClient(
            data_map={
                "profiles": {"user_id": "jan-2", "full_name": "Jan B", "role": "JANITOR", "is_active": True},
                "stations": stations_rows,
            },
            rpc_map={
                "get_my_work_area": [
                    {"role": "JANITOR", "assignment_mode": "CUSTOM", "assigned_station_codes": ["EXT-001"]}
                ]
            },
            user_id="jan-2",
        )
        monkeypatch.setattr(db, "client", janitor_custom)
        monkeypatch.setattr(db, "_create_user_client", lambda _t: janitor_custom)

        r2 = client.get("/api/dashboard/staff-stations", headers={"Authorization": "Bearer valid-jwt"})
        assert r2.status_code == 200
        d2 = r2.json()
        assert [s["station_id"] for s in d2["stations"]] == ["EXT-001"]
        assert d2["work_area"]["assignment_mode"] == "CUSTOM"

    def test_admin_janitors_list_update_and_empty_bin_area_rejection(self, monkeypatch):
        monkeypatch.setattr(db, "use_fixtures", False)
        stations_rows = [
            {
                "station_id": "u1",
                "station_code": "ST-001",
                "station_name": "Delta 1F",
                "campus_zone": "ON_CAMPUS",
                "is_active": True,
                "locations": {"location_name": "Main Campus", "latitude": 24.79, "longitude": 120.99, "is_active": True},
                "bins": [],
            },
            {
                "station_id": "u2",
                "station_code": "EXT-001",
                "station_name": "Outside Gate",
                "campus_zone": "OFF_CAMPUS",
                "is_active": True,
                "locations": {"location_name": "Off Campus", "latitude": 24.80, "longitude": 121.00, "is_active": True},
                "bins": [],
            },
        ]

        admin_client = _StubSupabaseClient(
            data_map={
                "profiles": {"user_id": "adm-1", "full_name": "Admin", "role": "ADMIN", "is_active": True},
                "stations": stations_rows,
            },
            rpc_map={
                "admin_list_janitors": [
                    {
                        "user_id": "jan-1",
                        "full_name": "Janitor One",
                        "email": "jan1@campus.edu",
                        "role": "JANITOR",
                        "is_active": True,
                        "assigned_station_codes": ["ST-001"],
                    }
                ],
                "admin_set_janitor_stations": lambda params: [
                    {
                        "user_id": params["p_janitor_user_id"],
                        "assigned_station_codes": params["p_station_codes"],
                    }
                ],
            },
            user_id="adm-1",
        )
        monkeypatch.setattr(db, "client", admin_client)
        monkeypatch.setattr(db, "_create_user_client", lambda _t: admin_client)

        res_list = client.get("/api/admin/janitors", headers={"Authorization": "Bearer valid-jwt"})
        assert res_list.status_code == 200
        body_list = res_list.json()
        assert body_list["migration_required"] is False
        assert len(body_list["janitors"]) == 1
        assert body_list["janitors"][0]["assigned_station_codes"] == ["ST-001"]
        assert body_list["janitors"][0]["assignment_mode"] == "CUSTOM"

        res_put = client.put(
            "/api/admin/janitors/jan-1/stations",
            json={"station_codes": ["ST-001", "EXT-001"]},
            headers={"Authorization": "Bearer valid-jwt"},
        )
        assert res_put.status_code == 200
        assert res_put.json()["assigned_station_codes"] == ["EXT-001", "ST-001"]
        assert res_put.json()["assignment_mode"] == "CUSTOM"

        # Empty list resets janitor back to ON_CAMPUS_DEFAULT
        res_reset = client.put(
            "/api/admin/janitors/jan-1/stations",
            json={"station_codes": []},
            headers={"Authorization": "Bearer valid-jwt"},
        )
        assert res_reset.status_code == 200
        assert res_reset.json()["assignment_mode"] == "ON_CAMPUS_DEFAULT"
        assert res_reset.json()["effective_station_codes"] == ["ST-001"]

        # Janitor trying to hit admin endpoint gets 403, and trying to empty blocked station gets 403
        janitor_client = _StubSupabaseClient(
            data_map={
                "profiles": {"user_id": "jan-1", "full_name": "Janitor One", "role": "JANITOR", "is_active": True},
                "stations": stations_rows,
            },
            rpc_map={
                "staff_empty_bins": RuntimeError(
                    "Off-campus station EXT-001 requires explicit admin work-area assignment (42501)"
                )
            },
            user_id="jan-1",
        )
        monkeypatch.setattr(db, "client", janitor_client)
        monkeypatch.setattr(db, "_create_user_client", lambda _t: janitor_client)

        assert client.get("/api/admin/janitors", headers={"Authorization": "Bearer valid-jwt"}).status_code == 403
        res_empty = client.post(
            "/api/bins/empty",
            json={"station_id": "EXT-001", "compartment": "all"},
            headers={"Authorization": "Bearer valid-jwt"},
        )
        assert res_empty.status_code == 403
        assert "off-campus station" in res_empty.json()["detail"].lower()
