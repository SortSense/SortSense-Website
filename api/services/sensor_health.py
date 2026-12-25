"""
SortSense Fleet ToF Sensor Health and Hardware Diagnostics Service.

Computes per-station and campus-wide sensor availability strictly from
configured hierarchical bins (floors -> disposal_areas -> bins), separating
verified HARDWARE ToF telemetry from SIMULATED, LEGACY, OFFLINE, and
SENSOR_ERROR readings.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List


def _as_dict(item: Any) -> Dict[str, Any]:
    """Normalize Pydantic models or dict records into plain dictionaries."""
    if isinstance(item, dict):
        return item
    if hasattr(item, "model_dump"):
        return item.model_dump()
    if hasattr(item, "dict"):
        return item.dict()
    raise TypeError(f"Unsupported station/bin record type: {type(item)!r}")


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def get_station_configured_bins(station: Any) -> List[Dict[str, Any]]:
    """
    Extract all active configured bins from a station's hierarchical
    floors -> disposal_areas -> bins structure without assuming 4 fixed slots.
    """
    raw = _as_dict(station)
    bins: List[Dict[str, Any]] = []
    for floor in raw.get("floors") or []:
        floor_d = _as_dict(floor)
        for area in floor_d.get("disposal_areas") or []:
            area_d = _as_dict(area)
            for bin_item in area_d.get("bins") or []:
                bin_d = _as_dict(bin_item)
                if bin_d.get("is_active") is not False:
                    bins.append(
                        {
                            **bin_d,
                            "_floor_name": floor_d.get("floor_name"),
                            "_area_name": area_d.get("area_name"),
                        }
                    )
    return bins


def is_station_live(station: Any) -> bool:
    """Return True only when the station is online and telemetry is not stale."""
    raw = _as_dict(station)
    return raw.get("is_online") is True and raw.get("is_stale") is not True


def has_cached_bin_reading(bin_item: Any) -> bool:
    """
    Return True when an individual configured bin has a finite, non-error fill
    reading regardless of staleness or reading source.
    """
    raw = _as_dict(bin_item)
    op_status = str(raw.get("operational_status") or "").upper()
    if op_status in ("SENSOR_ERROR", "OFFLINE"):
        return False
    return _is_finite_number(raw.get("fill_percentage"))


def is_bin_active_tof(bin_item: Any, station: Any) -> bool:
    """
    A bin counts as an Active ToF hardware sensor ONLY when:
      1) its parent station is live (is_online=True and is_stale!=True),
      2) fill_percentage is non-null and finite,
      3) operational_status is neither SENSOR_ERROR nor OFFLINE,
      4) reading_source == HARDWARE (excluding SIMULATED and LEGACY rows).
    """
    if not is_station_live(station):
        return False
    if not has_cached_bin_reading(bin_item):
        return False
    raw = _as_dict(bin_item)
    return str(raw.get("reading_source") or "").upper() == "HARDWARE"


def compute_station_sensor_health(station: Any) -> Dict[str, Any]:
    """Compute detailed ToF sensor health counters for a single station."""
    raw = _as_dict(station)
    station_id = str(raw.get("station_id") or "")
    station_name = str(raw.get("name") or station_id)
    live = is_station_live(raw)
    configured_bins = get_station_configured_bins(raw)

    active_tof = 0
    cached_readings = 0
    sensor_errors = 0
    simulated_readings = 0
    legacy_readings = 0
    offline_bins = 0

    for bin_item in configured_bins:
        op_status = str(bin_item.get("operational_status") or "").upper()
        source = str(bin_item.get("reading_source") or "").upper()

        if op_status == "SENSOR_ERROR":
            sensor_errors += 1
            continue
        if op_status == "OFFLINE":
            offline_bins += 1
            continue

        if has_cached_bin_reading(bin_item):
            cached_readings += 1
            if source == "SIMULATED":
                simulated_readings += 1
            elif source == "LEGACY":
                legacy_readings += 1
            elif live and source == "HARDWARE":
                active_tof += 1

    total_bins = len(configured_bins)
    offline_or_na = total_bins - active_tof
    tof_uptime_pct = round((active_tof / total_bins) * 100.0, 1) if total_bins > 0 else 0.0
    coverage_pct = round((cached_readings / total_bins) * 100.0, 1) if total_bins > 0 else 0.0

    if total_bins == 0:
        health_grade = "unconfigured"
    elif sensor_errors > 0:
        health_grade = "degraded"
    elif live and active_tof == total_bins:
        health_grade = "healthy"
    elif live and cached_readings > 0:
        health_grade = "partial"
    else:
        health_grade = "offline"

    return {
        "station_id": station_id,
        "station_name": station_name,
        "is_live": live,
        "connectivity_status": raw.get("connectivity_status", "UNKNOWN"),
        "health_grade": health_grade,
        "total_bins": total_bins,
        "active_tof": active_tof,
        "offline_or_na": offline_or_na,
        "offline_bins": offline_bins,
        "cached_readings": cached_readings,
        "sensor_errors": sensor_errors,
        "simulated_readings": simulated_readings,
        "legacy_readings": legacy_readings,
        "tof_uptime_pct": tof_uptime_pct,
        "telemetry_coverage_pct": coverage_pct,
    }


def compute_fleet_sensor_health(stations: Iterable[Any]) -> Dict[str, Any]:
    """Compute aggregate ToF sensor health metrics across all campus stations."""
    station_list = [_as_dict(s) for s in stations]
    per_station: Dict[str, Dict[str, Any]] = {}

    total_bins = 0
    active_tof = 0
    cached_readings = 0
    sensor_errors = 0
    simulated_readings = 0
    legacy_readings = 0
    live_stations = 0
    degraded_stations = 0

    for station in station_list:
        metrics = compute_station_sensor_health(station)
        sid = metrics["station_id"]
        per_station[sid] = metrics

        total_bins += metrics["total_bins"]
        active_tof += metrics["active_tof"]
        cached_readings += metrics["cached_readings"]
        sensor_errors += metrics["sensor_errors"]
        simulated_readings += metrics["simulated_readings"]
        legacy_readings += metrics["legacy_readings"]
        if metrics["is_live"]:
            live_stations += 1
        if metrics["health_grade"] in ("degraded", "offline"):
            degraded_stations += 1

    total_stations = len(station_list)
    tof_uptime_pct = round((active_tof / total_bins) * 100.0, 1) if total_bins > 0 else 0.0
    coverage_pct = round((cached_readings / total_bins) * 100.0, 1) if total_bins > 0 else 0.0

    return {
        "total_stations": total_stations,
        "live_stations": live_stations,
        "degraded_or_offline_stations": degraded_stations,
        "total_bins": total_bins,
        "active_tof": active_tof,
        "offline_or_na": total_bins - active_tof,
        "cached_readings": cached_readings,
        "sensor_errors": sensor_errors,
        "simulated_readings": simulated_readings,
        "legacy_readings": legacy_readings,
        "tof_uptime_pct": tof_uptime_pct,
        "telemetry_coverage_pct": coverage_pct,
        "per_station": per_station,
    }


def build_diagnostic_alerts(stations: Iterable[Any]) -> List[Dict[str, Any]]:
    """
    Inspect all stations and return prioritized hardware & telemetry alerts
    for staff diagnostics (sensor errors, stale/offline nodes, uncalibrated GPS,
    and simulated-only bins).
    """
    alerts: List[Dict[str, Any]] = []
    severity_rank = {"critical": 0, "warning": 1, "info": 2}

    for station in stations:
        raw = _as_dict(station)
        sid = str(raw.get("station_id") or "")
        name = str(raw.get("name") or sid)
        bins = get_station_configured_bins(raw)

        for bin_item in bins:
            op_status = str(bin_item.get("operational_status") or "").upper()
            if op_status == "SENSOR_ERROR":
                category = str(bin_item.get("category_name") or bin_item.get("category_slug") or "Unknown")
                alerts.append(
                    {
                        "severity": "critical",
                        "code": "TOF_SENSOR_ERROR",
                        "station_id": sid,
                        "station_name": name,
                        "bin_id": bin_item.get("bin_id"),
                        "category": category,
                        "floor_name": bin_item.get("_floor_name"),
                        "area_name": bin_item.get("_area_name"),
                        "message": f"{name} ({category}) reports SENSOR_ERROR.",
                        "recommended_action": "Inspect ToF lens obstruction and I2C wiring on ESP32-S3 node.",
                    }
                )

        if raw.get("is_stale") is True:
            alerts.append(
                {
                    "severity": "warning",
                    "code": "STATION_STALE",
                    "station_id": sid,
                    "station_name": name,
                    "bin_id": None,
                    "category": None,
                    "floor_name": None,
                    "area_name": None,
                    "message": f"{name} telemetry is stale; last report exceeded freshness window.",
                    "recommended_action": "Verify Wi-Fi connectivity and ESP32-S3 power supply.",
                }
            )
        elif raw.get("is_online") is not True:
            alerts.append(
                {
                    "severity": "warning",
                    "code": "STATION_OFFLINE",
                    "station_id": sid,
                    "station_name": name,
                    "bin_id": None,
                    "category": None,
                    "floor_name": None,
                    "area_name": None,
                    "message": f"{name} is currently offline.",
                    "recommended_action": "Check station hardware heartbeat or switch to manual inspection.",
                }
            )

        lat = raw.get("latitude")
        lng = raw.get("longitude")
        has_gps = _is_finite_number(lat) and _is_finite_number(lng) and (lat != 0 or lng != 0)
        if not has_gps:
            alerts.append(
                {
                    "severity": "info",
                    "code": "GPS_UNCALIBRATED",
                    "station_id": sid,
                    "station_name": name,
                    "bin_id": None,
                    "category": None,
                    "floor_name": None,
                    "area_name": None,
                    "message": f"{name} has no calibrated campus GPS coordinates.",
                    "recommended_action": "Calibrate station coordinates via QR GPS onboarding or Admin Station Management.",
                }
            )

        metrics = compute_station_sensor_health(raw)
        if metrics["total_bins"] > 0 and metrics["active_tof"] == 0 and metrics["simulated_readings"] > 0:
            alerts.append(
                {
                    "severity": "info",
                    "code": "SIMULATED_TELEMETRY_ONLY",
                    "station_id": sid,
                    "station_name": name,
                    "bin_id": None,
                    "category": None,
                    "floor_name": None,
                    "area_name": None,
                    "message": (
                        f"{name} has {metrics['simulated_readings']} simulated bin reading(s) "
                        "and no active physical ToF sensors."
                    ),
                    "recommended_action": "Pair physical ESP32-S3 hardware to upgrade readings to HARDWARE.",
                }
            )

    alerts.sort(key=lambda a: (severity_rank.get(a["severity"], 9), a["station_name"], a["code"]))
    return alerts

