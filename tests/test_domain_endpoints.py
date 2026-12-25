"""
Integration Tests for SortSense Domain Service FastAPI Endpoints.
"""

from __future__ import annotations

import csv
import io
import pytest
from fastapi.testclient import TestClient

from api.db import db
from api.index import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _use_memory_fixtures():
    prev = db.use_fixtures
    db.use_fixtures = True
    if not db.stations:
        db._seed_default_stations()
    try:
        yield
    finally:
        db.use_fixtures = prev


class TestCatalogEndpoint:
    def test_catalog_categories_default_and_filtered(self):
        res = client.get("/api/catalog/categories")
        assert res.status_code == 200
        body = res.json()
        assert body["count"] == 4
        assert [c["slug"] for c in body["categories"]] == ["plastic", "paper", "metal", "general"]

        filtered = client.get("/api/catalog/categories", params={"category": "paper", "query": "cardboard"})
        assert filtered.status_code == 200
        assert filtered.json()["count"] == 1
        assert filtered.json()["categories"][0]["slug"] == "paper"


class TestNearbyStationEndpoint:
    def test_nearby_stations_with_gps_and_category(self):
        res = client.get(
            "/api/stations/nearby",
            params={"lat": 24.7956, "lng": 120.9923, "category": "plastic"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["count"] >= 1
        assert body["user_location"] == [24.7956, 120.9923]
        assert body["recommended"] is not None
        assert body["stations"][0]["distance_meters"] is not None

    def test_nearby_stations_rejects_partial_coordinates(self):
        res = client.get("/api/stations/nearby", params={"lat": 24.7956})
        assert res.status_code == 400

    def test_nearby_stations_rejects_invalid_category(self):
        res = client.get("/api/stations/nearby", params={"category": "compost"})
        assert res.status_code == 400


class TestSensorHealthAndPriorityQueueEndpoints:
    def test_sensor_health_endpoint(self):
        res = client.get("/api/dashboard/sensor-health")
        assert res.status_code == 200
        body = res.json()
        assert "fleet" in body
        assert body["fleet"]["total_stations"] >= 1
        assert isinstance(body["alerts"], list)
        assert body["alert_count"] == len(body["alerts"])

    def test_priority_queue_with_and_without_route(self):
        res = client.get(
            "/api/dashboard/priority-queue",
            params={"lat": 24.7956, "lng": 120.9923, "plan_route": True},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["count"] >= 1
        assert isinstance(body["queue"], list)
        assert body["collection_route"] is not None
        assert "stops" in body["collection_route"]

        res_no_route = client.get("/api/dashboard/priority-queue", params={"plan_route": False})
        assert res_no_route.status_code == 200
        assert res_no_route.json()["collection_route"] is None

    def test_priority_queue_rejects_partial_gps(self):
        res = client.get("/api/dashboard/priority-queue", params={"lng": 120.9923})
        assert res.status_code == 400


class TestSustainabilityAndExportEndpoints:
    def test_sustainability_report_endpoint(self):
        res = client.get("/api/dashboard/analytics/sustainability")
        assert res.status_code == 200
        body = res.json()
        assert "diversion_rate_pct" in body
        assert "estimated_co2e_saved_kg" in body
        assert set(body["streams"].keys()) == {"plastic", "paper", "metal", "general"}

    def test_export_analytics_csv_and_json(self):
        res_csv = client.get("/api/dashboard/analytics/export", params={"format": "csv", "scope": "analytics"})
        assert res_csv.status_code == 200
        assert "text/csv" in res_csv.headers["content-type"]
        assert "sortsense-analytics-report.csv" in res_csv.headers["content-disposition"]
        rows = list(csv.reader(io.StringIO(res_csv.text)))
        assert rows[0] == ["section", "metric", "value", "unit"]

        res_json = client.get("/api/dashboard/analytics/export", params={"format": "json", "scope": "analytics"})
        assert res_json.status_code == 200
        assert "streams" in res_json.json()

    def test_export_stations_csv_and_json(self):
        res_csv = client.get("/api/dashboard/analytics/export", params={"format": "csv", "scope": "stations"})
        assert res_csv.status_code == 200
        assert "sortsense-stations-report.csv" in res_csv.headers["content-disposition"]
        rows = list(csv.reader(io.StringIO(res_csv.text)))
        assert rows[0][0] == "station_id"
        assert len(rows) > 1

        res_json = client.get("/api/dashboard/analytics/export", params={"format": "json", "scope": "stations"})
        assert res_json.status_code == 200
        assert res_json.json()["scope"] == "stations"
        assert res_json.json()["station_count"] >= 1

    def test_root_unprefixed_routes_also_registered(self):
        res = client.get("/catalog/categories")
        assert res.status_code == 200
        assert res.json()["count"] == 4

