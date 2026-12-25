"""
Unit Tests for SortSense Python Domain Services and Campus Traffic Simulator.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import pytest

from api.services.categories import (
    CATEGORY_CATALOG,
    get_category_by_slug,
    list_categories,
    search_categories,
)
from api.services.dispatch import (
    build_priority_queue,
    plan_collection_route,
    score_station_urgency,
)
from api.services.locator import (
    compute_bin_availability,
    estimate_walk_minutes,
    format_updated_relative,
    has_valid_coordinates,
    haversine_distance_meters,
    normalize_station_for_locator,
    rank_nearby_stations,
    recommend_best_station,
)
from api.services.reports import (
    compute_sustainability_metrics,
    render_analytics_csv,
    render_stations_csv,
)
from api.services.sensor_health import (
    build_diagnostic_alerts,
    compute_fleet_sensor_health,
    compute_station_sensor_health,
    get_station_configured_bins,
    has_cached_bin_reading,
    is_bin_active_tof,
    is_station_live,
)
from scripts.simulate_campus import (
    CampusTrafficSimulator,
    StationSimProfile,
    main as simulator_main,
    run_simulation,
)


def _sample_hierarchical_station(
    station_id: str = "NTHU-SHUIMU",
    name: str = "Shuimu Student Center",
    lat: float | None = 24.7963,
    lng: float | None = 120.9917,
    is_online: bool = True,
    is_stale: bool = False,
    bins: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    if bins is None:
        bins = [
            {
                "bin_id": "bin-pl",
                "category_slug": "plastic",
                "category_name": "Plastic",
                "capacity_liters": 60.0,
                "fill_percentage": 88.0,
                "operational_status": "NORMAL",
                "reading_source": "HARDWARE",
                "is_active": True,
                "updated_at": "2026-11-22T10:00:00Z",
            },
            {
                "bin_id": "bin-pa",
                "category_slug": "paper",
                "category_name": "Paper",
                "capacity_liters": 60.0,
                "fill_percentage": 64.0,
                "operational_status": "NORMAL",
                "reading_source": "SIMULATED",
                "is_active": True,
                "updated_at": "2026-11-22T10:00:00Z",
            },
            {
                "bin_id": "bin-me",
                "category_slug": "metal",
                "category_name": "Metal",
                "capacity_liters": 50.0,
                "fill_percentage": 22.0,
                "operational_status": "NORMAL",
                "reading_source": "LEGACY",
                "is_active": True,
                "updated_at": "2026-11-22T10:00:00Z",
            },
            {
                "bin_id": "bin-ge",
                "category_slug": "general",
                "category_name": "General Waste",
                "capacity_liters": 60.0,
                "fill_percentage": None,
                "operational_status": "SENSOR_ERROR",
                "reading_source": "HARDWARE",
                "is_active": True,
                "updated_at": "2026-11-22T10:00:00Z",
            },
        ]

    return {
        "station_id": station_id,
        "name": name,
        "location_name": "NTHU Main Campus",
        "description": "Main lobby waste bank",
        "latitude": lat,
        "longitude": lng,
        "is_online": is_online,
        "connectivity_status": "ONLINE" if is_online else "OFFLINE",
        "is_stale": is_stale,
        "has_sensor_error": any(b.get("operational_status") == "SENSOR_ERROR" for b in bins),
        "sensor_error_categories": [
            b["category_slug"]
            for b in bins
            if b.get("operational_status") == "SENSOR_ERROR"
        ],
        "max_fill_pct": max(
            (b["fill_percentage"] for b in bins if isinstance(b.get("fill_percentage"), (int, float))),
            default=None,
        ),
        "status_color": "red",
        "fill_levels": {"plastic": 88.0, "paper": 64.0, "metal": 22.0, "general": None},
        "updated_at": "2026-11-22T10:00:00Z",
        "floors": [
            {
                "floor_id": "fl-1",
                "floor_name": "1F",
                "floor_order": 1,
                "disposal_areas": [
                    {"area_id": "ar-1", "area_name": "Main Hallway", "bins": bins}
                ],
            }
        ],
    }


class TestCategoryCatalog:
    def test_standard_four_streams_present(self):
        cats = list_categories()
        assert len(cats) == 4
        assert [c["slug"] for c in cats] == ["plastic", "paper", "metal", "general"]
        cats[0]["name"] = "MUTATED"
        assert CATEGORY_CATALOG[0]["name"] == "Plastic"

    def test_lookup_by_slug(self):
        plastic = get_category_by_slug("  PLASTIC ")
        assert plastic is not None
        assert plastic["color"] == "#38A6A0"
        assert get_category_by_slug("glass") is None
        assert get_category_by_slug(None) is None

    def test_search_categories_by_query_and_tab(self):
        assert len(search_categories(query="cardboard")) == 1
        assert search_categories(query="cardboard")[0]["slug"] == "paper"
        assert len(search_categories(query="batteries")) == 2
        assert len(search_categories(category="metal", query="cans")) == 1
        assert search_categories(category="plastic", query="tissues") == []
        assert len(search_categories(category="all")) == 4


class TestSensorHealthService:
    def test_configured_bins_skips_inactive(self):
        station = _sample_hierarchical_station(
            bins=[
                {
                    "bin_id": "b1",
                    "category_slug": "plastic",
                    "category_name": "Plastic",
                    "fill_percentage": 30.0,
                    "operational_status": "NORMAL",
                    "reading_source": "HARDWARE",
                    "is_active": True,
                },
                {
                    "bin_id": "b2",
                    "category_slug": "paper",
                    "category_name": "Paper",
                    "fill_percentage": 40.0,
                    "operational_status": "NORMAL",
                    "reading_source": "HARDWARE",
                    "is_active": False,
                },
            ]
        )
        configured = get_station_configured_bins(station)
        assert len(configured) == 1
        assert configured[0]["bin_id"] == "b1"

    def test_active_tof_requires_live_hardware_non_error(self):
        station = _sample_hierarchical_station(is_online=True, is_stale=False)
        bins = get_station_configured_bins(station)
        assert is_station_live(station) is True
        assert is_bin_active_tof(bins[0], station) is True
        assert is_bin_active_tof(bins[1], station) is False
        assert is_bin_active_tof(bins[2], station) is False
        assert is_bin_active_tof(bins[3], station) is False
        assert has_cached_bin_reading(bins[3]) is False

        stale_station = _sample_hierarchical_station(is_online=True, is_stale=True)
        assert is_station_live(stale_station) is False
        assert is_bin_active_tof(bins[0], stale_station) is False

    def test_station_and_fleet_sensor_health_counters(self):
        st1 = _sample_hierarchical_station("ST-1", "Station One")
        st2 = _sample_hierarchical_station(
            "ST-2",
            "Station Two",
            is_online=True,
            bins=[
                {
                    "bin_id": "b2-1",
                    "category_slug": "plastic",
                    "category_name": "Plastic",
                    "fill_percentage": 25.0,
                    "operational_status": "NORMAL",
                    "reading_source": "HARDWARE",
                    "is_active": True,
                },
                {
                    "bin_id": "b2-2",
                    "category_slug": "paper",
                    "category_name": "Paper",
                    "fill_percentage": 50.0,
                    "operational_status": "NORMAL",
                    "reading_source": "HARDWARE",
                    "is_active": True,
                },
            ],
        )

        h1 = compute_station_sensor_health(st1)
        assert h1["total_bins"] == 4
        assert h1["active_tof"] == 1
        assert h1["simulated_readings"] == 1
        assert h1["legacy_readings"] == 1
        assert h1["sensor_errors"] == 1
        assert h1["offline_or_na"] == 3
        assert h1["health_grade"] == "degraded"

        h2 = compute_station_sensor_health(st2)
        assert h2["health_grade"] == "healthy"
        assert h2["tof_uptime_pct"] == 100.0

        fleet = compute_fleet_sensor_health([st1, st2])
        assert fleet["total_stations"] == 2
        assert fleet["live_stations"] == 2
        assert fleet["total_bins"] == 6
        assert fleet["active_tof"] == 3
        assert fleet["sensor_errors"] == 1
        assert fleet["tof_uptime_pct"] == 50.0
        assert set(fleet["per_station"].keys()) == {"ST-1", "ST-2"}

    def test_diagnostic_alerts_ordering_and_codes(self):
        st_err = _sample_hierarchical_station("ST-ERR", "Delta 1F")
        st_offline = _sample_hierarchical_station(
            "ST-OFF",
            "Library",
            lat=None,
            lng=None,
            is_online=False,
            bins=[
                {
                    "bin_id": "sim-1",
                    "category_slug": "plastic",
                    "category_name": "Plastic",
                    "fill_percentage": 40.0,
                    "operational_status": "NORMAL",
                    "reading_source": "SIMULATED",
                    "is_active": True,
                }
            ],
        )
        alerts = build_diagnostic_alerts([st_offline, st_err])
        codes = [a["code"] for a in alerts]
        assert alerts[0]["severity"] == "critical"
        assert alerts[0]["code"] == "TOF_SENSOR_ERROR"
        assert "STATION_OFFLINE" in codes
        assert "GPS_UNCALIBRATED" in codes
        assert "SIMULATED_TELEMETRY_ONLY" in codes


class TestLocatorService:
    def test_haversine_and_walk_time(self):
        dist = haversine_distance_meters((24.7956, 120.9923), (24.7949, 120.9936))
        assert 130 <= dist <= 180
        assert haversine_distance_meters((24.7956, 120.9923), (24.7956, 120.9923)) == 0
        assert estimate_walk_minutes(0) == 1
        assert estimate_walk_minutes(240) == 3
        with pytest.raises(ValueError):
            estimate_walk_minutes(100, walking_speed_m_per_min=0)

    def test_coordinate_validation_and_bin_availability(self):
        assert has_valid_coordinates(24.7956, 120.9923) is True
        assert has_valid_coordinates(0.0, 0.0) is False
        assert has_valid_coordinates(None, 120.99) is False
        assert has_valid_coordinates(95.0, 120.0) is False

        assert compute_bin_availability(30.0, True) == "available"
        assert compute_bin_availability(60.0, True) == "nearly-full"
        assert compute_bin_availability(85.0, True) == "full"
        assert compute_bin_availability(20.0, False) == "unknown"
        assert compute_bin_availability(20.0, True, "SENSOR_ERROR") == "unknown"

    def test_relative_timestamp_formatting(self):
        now = datetime(2026, 11, 22, 12, 0, 0, tzinfo=timezone.utc)
        assert format_updated_relative(None, now=now) == "No reading"
        assert format_updated_relative("invalid", now=now) == "No reading"
        assert format_updated_relative((now - timedelta(seconds=25)).isoformat(), now=now) == "25 sec ago"
        assert format_updated_relative((now - timedelta(minutes=14)).isoformat(), now=now) == "14 min ago"
        assert format_updated_relative((now - timedelta(hours=5)).isoformat(), now=now) == "5 hr ago"
        assert format_updated_relative((now - timedelta(days=3)).isoformat(), now=now) == "3 d ago"

    def test_ranking_and_recommendation(self):
        near_available = _sample_hierarchical_station(
            "ST-NEAR",
            "Delta Building",
            lat=24.7956,
            lng=120.9923,
            bins=[
                {
                    "bin_id": "n-pl",
                    "category_slug": "plastic",
                    "category_name": "Plastic",
                    "fill_percentage": 20.0,
                    "operational_status": "NORMAL",
                    "reading_source": "HARDWARE",
                    "is_active": True,
                }
            ],
        )
        far_full = _sample_hierarchical_station(
            "ST-FAR",
            "Engineering Hall",
            lat=24.7900,
            lng=120.9990,
            bins=[
                {
                    "bin_id": "f-pl",
                    "category_slug": "plastic",
                    "category_name": "Plastic",
                    "fill_percentage": 95.0,
                    "operational_status": "NORMAL",
                    "reading_source": "HARDWARE",
                    "is_active": True,
                }
            ],
        )
        test_st = _sample_hierarchical_station("RLS-TEST-STATION", "RLS Test Station", lat=24.7956, lng=120.9923)

        ranked = rank_nearby_stations(
            [test_st, far_full, near_available],
            user_lat=24.7956,
            user_lng=120.9923,
            category="plastic",
        )
        assert ranked[0]["station_id"] == "ST-NEAR"
        assert ranked[-1]["station_id"] == "RLS-TEST-STATION"

        rec = recommend_best_station(ranked, category="plastic")
        assert rec is not None
        assert rec["station_id"] == "ST-NEAR"
        assert "Plastic recycling" in rec["reason"]

        only_avail = rank_nearby_stations(
            [far_full, near_available],
            category="plastic",
            only_available=True,
        )
        assert [s["station_id"] for s in only_avail] == ["ST-NEAR"]

        with pytest.raises(ValueError):
            rank_nearby_stations([near_available], category="organic")

    def test_normalize_fallback_flat_station(self):
        flat = {
            "station_id": "ST-FLAT",
            "name": "Flat Station",
            "latitude": 24.795,
            "longitude": 120.992,
            "is_online": True,
            "fill_levels": {"plastic": 15.0, "paper": 65.0, "metal": 90.0, "general": 10.0},
            "updated_at": "2026-11-22T10:00:00Z",
            "floors": [],
        }
        norm = normalize_station_for_locator(flat)
        assert norm["total_bins"] == 4
        assert norm["available_bins"] == 2


class TestDispatchAndRoutePlanner:
    def test_urgency_scoring_and_priority_ordering(self):
        critical = _sample_hierarchical_station("ST-CRIT", "Critical Station", lat=24.7963, lng=120.9917)
        normal = _sample_hierarchical_station(
            "ST-OK",
            "Calm Station",
            lat=24.7950,
            lng=120.9930,
            bins=[
                {
                    "bin_id": "ok-1",
                    "category_slug": "plastic",
                    "category_name": "Plastic",
                    "capacity_liters": 50.0,
                    "fill_percentage": 18.0,
                    "operational_status": "NORMAL",
                    "reading_source": "HARDWARE",
                    "is_active": True,
                }
            ],
        )

        sc_crit = score_station_urgency(critical)
        sc_ok = score_station_urgency(normal)
        assert sc_crit["priority_tier"] == "critical"
        assert sc_ok["priority_tier"] == "normal"
        assert sc_crit["urgency_score"] > sc_ok["urgency_score"]

        queue = build_priority_queue([normal, critical])
        assert queue[0]["station_id"] == "ST-CRIT"
        assert queue[1]["station_id"] == "ST-OK"

    def test_collection_route_planning(self):
        s1 = _sample_hierarchical_station("ST-A", "Delta", lat=24.7956, lng=120.9923)
        s2 = _sample_hierarchical_station(
            "ST-B",
            "Library",
            lat=24.7949,
            lng=120.9936,
            bins=[
                {
                    "bin_id": "b-lib",
                    "category_slug": "paper",
                    "category_name": "Paper",
                    "capacity_liters": 60.0,
                    "fill_percentage": 76.0,
                    "operational_status": "NORMAL",
                    "reading_source": "HARDWARE",
                    "is_active": True,
                }
            ],
        )
        route = plan_collection_route([s2, s1], start_lat=24.7955, start_lng=120.9922, min_fill_pct=60.0)
        assert route["stop_count"] == 2
        assert route["stops"][0]["station_id"] == "ST-A"
        assert route["stops"][0]["stop_order"] == 1
        assert route["stops"][1]["stop_order"] == 2
        assert route["total_distance_meters"] > 0
        assert route["estimated_total_minutes"] >= route["estimated_service_minutes"]

        empty_route = plan_collection_route([], min_fill_pct=60.0)
        assert empty_route["stop_count"] == 0


class TestSustainabilityReports:
    def test_sustainability_kpis_and_csv_outputs(self):
        analytics = {
            "total_items_today": 100,
            "sorting_accuracy_pct": 88.0,
            "breakdown": {"plastic": 40, "paper": 30, "metal": 10, "general": 20},
        }
        events = [
            {
                "event_id": "ev-1",
                "station_id": "ST-001",
                "waste_category": "plastic",
                "dropped_in_bin": "plastic",
                "confidence": 0.94,
                "is_correct_sort": True,
                "timestamp": "2026-11-22T09:00:00Z",
            },
            {
                "event_id": "ev-2",
                "station_id": "ST-001",
                "waste_category": "paper",
                "dropped_in_bin": "general",
                "confidence": 0.76,
                "is_correct_sort": False,
                "timestamp": "2026-11-22T09:05:00Z",
            },
        ]
        stations = [_sample_hierarchical_station()]

        metrics = compute_sustainability_metrics(analytics, stations=stations, recent_events=events)
        assert metrics["recyclable_items_today"] == 80
        assert metrics["diversion_rate_pct"] == 80.0
        assert metrics["avg_ai_confidence_pct"] == 85.0
        assert metrics["contamination_rate_pct"] == 50.0
        assert metrics["estimated_diverted_mass_kg"] > 0
        assert metrics["estimated_co2e_saved_kg"] > 0
        assert metrics["top_contamination_stations"][0]["station_id"] == "ST-001"
        assert metrics["fleet_summary"]["total_bins"] == 4

        csv_text = render_analytics_csv(analytics, stations=stations, recent_events=events)
        rows = list(csv.reader(io.StringIO(csv_text)))
        assert rows[0] == ["section", "metric", "value", "unit"]
        assert any(r[:2] == ["summary", "diversion_rate_pct"] and r[2] == "80.0" for r in rows)
        assert any(r and r[0] == "ev-1" for r in rows)

        st_csv = render_stations_csv(stations)
        st_rows = list(csv.reader(io.StringIO(st_csv)))
        assert st_rows[0][0] == "station_id"
        assert len(st_rows) == 5


class TestCampusTrafficSimulator:
    def test_deterministic_seeded_simulation(self):
        sim_a = CampusTrafficSimulator(seed=123)
        sim_b = CampusTrafficSimulator(seed=123)
        ts = datetime(2026, 11, 22, 10, 0, 0, tzinfo=timezone.utc)
        rounds_a = sim_a.step_round(mode="full", timestamp=ts)
        rounds_b = sim_b.step_round(mode="full", timestamp=ts)
        assert rounds_a == rounds_b
        assert len(rounds_a) == 8

    def test_auto_empty_threshold_resets_overflow(self):
        profile = StationSimProfile(
            station_id="ST-FULL",
            name="Full Station",
            latitude=24.79,
            longitude=120.99,
            fill_levels={"plastic": 97.5, "paper": 97.5, "metal": 97.5, "general": 97.5},
            drop_fill_increment_range=(2.0, 3.0),
        )
        sim = CampusTrafficSimulator(profiles=[profile], seed=7, auto_empty_at_pct=98.0)
        event = sim.generate_drop_event(profile)
        dropped = event["dropped_in_bin"]
        assert 2.0 <= profile.fill_levels[dropped] <= 8.0

    def test_run_simulation_dry_run_and_custom_sender(self):
        dry = run_simulation("http://127.0.0.1:8000", mode="dry-run", rounds=2, seed=9)
        assert dry["total_sent"] == 16
        assert dry["total_ok"] == 16
        assert dry["total_errors"] == 0

        captured = []

        def fake_sender(base_url, path, payload, device_key):
            captured.append((path, device_key))
            return 200, '{"status":"ok"}'

        live = run_simulation(
            "http://127.0.0.1:8000",
            mode="telemetry",
            rounds=1,
            seed=9,
            device_key="demo-key",
            sender=fake_sender,
        )
        assert live["total_sent"] == 4
        assert live["total_ok"] == 4
        assert all(key == "demo-key" for _, key in captured)
        assert simulator_main(["--mode", "dry-run", "--rounds", "1", "--seed", "1"]) == 0

