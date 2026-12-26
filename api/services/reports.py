"""
SortSense Sustainability Impact Analytics and CSV/JSON Export Service.

Transforms raw recycling drop breakdowns, AI classification event logs, and
station fill telemetry into actionable campus sustainability metrics (diversion
rate, estimated recovered mass, avoided CO2e emissions, confidence averages)
and standards-compliant downloadable CSV reports.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

from api.services.categories import (
    CATEGORY_CATALOG,
    CATEGORY_COLORS,
    CATEGORY_LABELS,
    STANDARD_CATEGORY_SLUGS,
)
from api.services.sensor_health import compute_fleet_sensor_health, get_station_configured_bins

try:
    _TAIPEI_TZ = ZoneInfo("Asia/Taipei")
except Exception:
    _TAIPEI_TZ = timezone(timedelta(hours=8), name="Asia/Taipei")

VALID_ANALYTICS_RANGES: Tuple[str, ...] = ("today", "7d", "30d", "all")
RANGE_LABELS: Dict[str, str] = {
    "today": "Today",
    "7d": "Last 7 Days",
    "30d": "Last 30 Days",
    "all": "All Time",
}
RECYCLABLE_SLUGS: Tuple[str, ...] = ("plastic", "paper", "metal")

_MISTAKE_ADVICE: Dict[Tuple[str, str], str] = {
    ("paper", "general"): "Clarify clean vs. food-soiled paper rules near beverage/food spots.",
    ("plastic", "general"): "Remind students to empty liquids and place clean bottles/cups in Plastic.",
    ("metal", "general"): "Highlight that rinsed aluminum cans & foil containers belong in Metal.",
    ("general", "plastic"): "Add signage warning against putting food wrappers or styrofoam in Plastic.",
    ("general", "paper"): "Remind students that greasy lunchboxes and tissues belong in General Waste.",
    ("general", "metal"): "Flag non-metal packaging so metal recycling stays uncontaminated.",
    ("plastic", "paper"): "Differentiate plastic-lined cold cups from paper cartons at bin headers.",
    ("paper", "plastic"): "Clarify paper cups/cartons vs. clear PET bottles with visual icons.",
    ("metal", "plastic"): "Separate aluminum beverage cans from plastic drink bottles at signage.",
    ("plastic", "metal"): "Highlight PET bottle icons on the Plastic compartment label.",
    ("paper", "metal"): "Review bin label spacing between Paper and Metal openings.",
    ("metal", "paper"): "Review bin label spacing between Metal and Paper openings.",
}


def normalize_analytics_range(raw: Optional[str]) -> str:
    """Normalize a requested analytics time range into today | 7d | 30d | all."""
    cleaned = str(raw or "today").strip().lower()
    return cleaned if cleaned in VALID_ANALYTICS_RANGES else "today"


def get_taipei_range_utc_bounds(
    time_range: str = "today",
    now: Optional[datetime] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Return [start_utc_iso, end_utc_iso) for an Asia/Taipei calendar window.
    Returns (None, None) when time_range == 'all'.
    """
    norm = normalize_analytics_range(time_range)
    if norm == "all":
        return None, None

    ref = now.astimezone(_TAIPEI_TZ) if now else datetime.now(_TAIPEI_TZ)
    end_taipei = ref.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    days = 1 if norm == "today" else (7 if norm == "7d" else 30)
    start_taipei = end_taipei - timedelta(days=days)

    return (
        start_taipei.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        end_taipei.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def _parse_iso_dt(ts: Optional[str]) -> Optional[datetime]:
    if not ts or not isinstance(ts, str):
        return None
    try:
        cleaned = ts.strip()
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _normalize_slug(value: Optional[str]) -> str:
    if not value or not isinstance(value, str):
        return "unknown"
    low = value.strip().lower()
    if low.startswith("plastic"):
        return "plastic"
    if low.startswith("paper"):
        return "paper"
    if low.startswith("metal"):
        return "metal"
    if low.startswith("general"):
        return "general"
    return "unknown"


def _normalize_confidence(raw: Any) -> Optional[float]:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    val = float(raw)
    if val > 1.0:
        val = val / 100.0
    return max(0.0, min(1.0, val))


def compute_behavior_analytics(
    events: Iterable[Any],
    *,
    time_range: str = "today",
    station_id: Optional[str] = None,
    recent_limit: int = 50,
) -> Dict[str, Any]:
    """
    Compute student waste-sorting behavior evaluation analytics from drop events:
      - Student Sorting Accuracy & Contamination Rate (derived from AI predicted vs. actual bin)
      - Clean Recyclables Diversion Rate + estimated recovered mass (kg) & avoided CO2e (kg)
      - Peak Activity Hour (Asia/Taipei)
      - AI Verification Reliability (avg confidence, high-confidence student mistakes vs. ambiguous drops)
      - 4x4 Confusion Matrix (AI Predicted x Deposited Bin) & Top Mis-Sorting Patterns
      - Unified Per-Stream Accuracy & Volume Breakdown
    """
    norm_range = normalize_analytics_range(time_range)
    norm_station = (
        station_id.strip()
        if isinstance(station_id, str) and station_id.strip() and station_id.strip().lower() != "all"
        else None
    )

    catalog_by_slug = {c["slug"]: c for c in CATEGORY_CATALOG}
    confusion: Dict[str, Dict[str, int]] = {
        pred: {dep: 0 for dep in STANDARD_CATEGORY_SLUGS}
        for pred in STANDARD_CATEGORY_SLUGS
    }
    predicted_counts: Dict[str, int] = {slug: 0 for slug in STANDARD_CATEGORY_SLUGS}
    deposited_counts: Dict[str, int] = {slug: 0 for slug in STANDARD_CATEGORY_SLUGS}
    stream_evaluated: Dict[str, int] = {slug: 0 for slug in STANDARD_CATEGORY_SLUGS}
    stream_correct: Dict[str, int] = {slug: 0 for slug in STANDARD_CATEGORY_SLUGS}
    clean_recyclable_counts: Dict[str, int] = {slug: 0 for slug in RECYCLABLE_SLUGS}
    hourly_counts: Dict[int, int] = {}

    normalized_events: List[Dict[str, Any]] = []
    confidences: List[float] = []
    evaluated_drops = 0
    correct_sorts = 0
    incorrect_sorts = 0
    high_confidence_errors = 0
    low_confidence_drops = 0

    for raw_ev in events:
        ev = _as_dict(raw_ev)
        ev_station = str(ev.get("station_id") or "Unknown").strip()
        if norm_station and ev_station != norm_station:
            continue

        pred = _normalize_slug(ev.get("waste_category"))
        dep = _normalize_slug(ev.get("dropped_in_bin"))
        conf = _normalize_confidence(ev.get("confidence"))

        explicit_correct = ev.get("is_correct_sort")
        if isinstance(explicit_correct, bool):
            is_correct: Optional[bool] = explicit_correct
        elif pred in STANDARD_CATEGORY_SLUGS and dep in STANDARD_CATEGORY_SLUGS:
            is_correct = pred == dep
        else:
            is_correct = None

        if pred in predicted_counts:
            predicted_counts[pred] += 1
        if dep in deposited_counts:
            deposited_counts[dep] += 1

        if pred in STANDARD_CATEGORY_SLUGS and dep in STANDARD_CATEGORY_SLUGS:
            confusion[pred][dep] += 1

        if is_correct is not None:
            evaluated_drops += 1
            if pred in stream_evaluated:
                stream_evaluated[pred] += 1
            if is_correct:
                correct_sorts += 1
                if pred in stream_correct:
                    stream_correct[pred] += 1
                if pred in clean_recyclable_counts:
                    clean_recyclable_counts[pred] += 1
            else:
                incorrect_sorts += 1
                if conf is not None and conf >= 0.80:
                    high_confidence_errors += 1

        if conf is not None:
            confidences.append(conf)
            if conf < 0.70:
                low_confidence_drops += 1

        ts_raw = ev.get("timestamp")
        dt = _parse_iso_dt(ts_raw)
        if dt is not None:
            hour_local = dt.astimezone(_TAIPEI_TZ).hour
            hourly_counts[hour_local] = hourly_counts.get(hour_local, 0) + 1

        normalized_events.append(
            {
                "event_id": str(ev.get("event_id") or ""),
                "station_id": ev_station,
                "waste_category": pred,
                "dropped_in_bin": dep,
                "confidence": round(conf, 4) if conf is not None else 0.0,
                "is_correct_sort": is_correct,
                "timestamp": str(ts_raw or ""),
            }
        )

    total_drops = len(normalized_events)
    sorting_accuracy_pct = (
        round((correct_sorts / evaluated_drops) * 100.0, 1)
        if evaluated_drops > 0
        else None
    )
    contamination_rate_pct = (
        round((incorrect_sorts / evaluated_drops) * 100.0, 1)
        if evaluated_drops > 0
        else None
    )

    clean_recyclables_count = sum(clean_recyclable_counts.values())
    gross_recyclables_count = sum(predicted_counts[s] for s in RECYCLABLE_SLUGS)
    general_waste_count = predicted_counts["general"]
    diversion_denom = evaluated_drops if evaluated_drops > 0 else total_drops
    clean_diversion_rate_pct = (
        round((clean_recyclables_count / diversion_denom) * 100.0, 1)
        if diversion_denom > 0
        else 0.0
    )

    total_diverted_mass_kg = 0.0
    total_co2e_saved_kg = 0.0
    streams_list: List[Dict[str, Any]] = []

    for slug in STANDARD_CATEGORY_SLUGS:
        meta = catalog_by_slug[slug]
        pred_count = predicted_counts[slug]
        dep_count = deposited_counts[slug]
        ev_count = stream_evaluated[slug]
        corr_count = stream_correct[slug]
        incorr_count = max(0, ev_count - corr_count)
        acc_pct = round((corr_count / ev_count) * 100.0, 1) if ev_count > 0 else None
        share_pct = round((pred_count / total_drops) * 100.0, 1) if total_drops > 0 else 0.0

        clean_count = clean_recyclable_counts.get(slug, 0)
        mass_kg = round(clean_count * float(meta["avg_item_mass_kg"]), 3)
        co2e_kg = round(mass_kg * float(meta["co2e_saved_per_kg"]), 3)
        if slug in RECYCLABLE_SLUGS:
            total_diverted_mass_kg += mass_kg
            total_co2e_saved_kg += co2e_kg

        streams_list.append(
            {
                "category": slug,
                "label": CATEGORY_LABELS[slug],
                "color": CATEGORY_COLORS[slug],
                "predicted_count": pred_count,
                "deposited_count": dep_count,
                "share_pct": share_pct,
                "evaluated_count": ev_count,
                "correct_count": corr_count,
                "incorrect_count": incorr_count,
                "accuracy_pct": acc_pct,
                "estimated_mass_kg": mass_kg,
                "estimated_co2e_saved_kg": co2e_kg,
            }
        )

    mistake_pairs: List[Tuple[int, str, str]] = []
    for pred in STANDARD_CATEGORY_SLUGS:
        for dep in STANDARD_CATEGORY_SLUGS:
            if pred == dep:
                continue
            cnt = confusion[pred][dep]
            if cnt > 0:
                mistake_pairs.append((cnt, pred, dep))
    mistake_pairs.sort(key=lambda item: (-item[0], item[1], item[2]))

    top_mistakes: List[Dict[str, Any]] = []
    for cnt, pred, dep in mistake_pairs[:4]:
        err_share = round((cnt / incorrect_sorts) * 100.0, 1) if incorrect_sorts > 0 else 0.0
        top_mistakes.append(
            {
                "predicted": pred,
                "predicted_label": CATEGORY_LABELS[pred],
                "deposited": dep,
                "deposited_label": CATEGORY_LABELS[dep],
                "count": cnt,
                "share_of_errors_pct": err_share,
                "advice": _MISTAKE_ADVICE.get(
                    (pred, dep),
                    f"Add clearer bin signage distinguishing {CATEGORY_LABELS[pred]} from {CATEGORY_LABELS[dep]}.",
                ),
            }
        )

    avg_confidence_pct = (
        round((sum(confidences) / len(confidences)) * 100.0, 1)
        if confidences
        else None
    )

    peak_hour_label: Optional[str] = None
    peak_hour_count = 0
    if hourly_counts:
        best_hour, peak_hour_count = max(
            hourly_counts.items(),
            key=lambda kv: (kv[1], -kv[0]),
        )
        next_hour = (best_hour + 1) % 24
        peak_hour_label = f"{best_hour:02d}:00–{next_hour:02d}:00"

    normalized_events.sort(key=lambda ev: ev.get("timestamp") or "", reverse=True)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "time_range": norm_range,
        "range_label": RANGE_LABELS[norm_range],
        "station_id": norm_station,
        "total_drops": total_drops,
        "evaluated_drops": evaluated_drops,
        "correct_sorts": correct_sorts,
        "incorrect_sorts": incorrect_sorts,
        "sorting_accuracy_pct": sorting_accuracy_pct,
        "contamination_rate_pct": contamination_rate_pct,
        "clean_recyclables_count": clean_recyclables_count,
        "gross_recyclables_count": gross_recyclables_count,
        "general_waste_count": general_waste_count,
        "clean_diversion_rate_pct": clean_diversion_rate_pct,
        "estimated_diverted_mass_kg": round(total_diverted_mass_kg, 3),
        "estimated_co2e_saved_kg": round(total_co2e_saved_kg, 3),
        "avg_ai_confidence_pct": avg_confidence_pct,
        "high_confidence_errors": high_confidence_errors,
        "low_confidence_drops": low_confidence_drops,
        "peak_hour_label": peak_hour_label,
        "peak_hour_count": peak_hour_count,
        "breakdown": predicted_counts,
        "confusion_matrix": confusion,
        "top_mistakes": top_mistakes,
        "streams": streams_list,
        "recent_events": normalized_events[: max(0, int(recent_limit))],
    }


def render_behavior_analytics_csv(report: Dict[str, Any]) -> str:
    """Serialize student-behavior analytics (KPIs, stream accuracy, confusion matrix, events) to CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)

    writer.writerow(["section", "metric", "value", "unit"])
    writer.writerow(["summary", "generated_at", report.get("generated_at", ""), "iso8601"])
    writer.writerow(["summary", "time_range", report.get("range_label", ""), "window"])
    writer.writerow(["summary", "station_scope", report.get("station_id") or "ALL_STATIONS", "station_code"])
    writer.writerow(["summary", "total_drops", report.get("total_drops", 0), "items"])
    writer.writerow(["summary", "evaluated_drops", report.get("evaluated_drops", 0), "items"])
    writer.writerow(["summary", "correct_sorts", report.get("correct_sorts", 0), "items"])
    writer.writerow(["summary", "incorrect_sorts", report.get("incorrect_sorts", 0), "items"])
    writer.writerow(["summary", "sorting_accuracy_pct", "" if report.get("sorting_accuracy_pct") is None else report["sorting_accuracy_pct"], "%"])
    writer.writerow(["summary", "contamination_rate_pct", "" if report.get("contamination_rate_pct") is None else report["contamination_rate_pct"], "%"])
    writer.writerow(["summary", "clean_recyclables_count", report.get("clean_recyclables_count", 0), "items"])
    writer.writerow(["summary", "clean_diversion_rate_pct", report.get("clean_diversion_rate_pct", 0.0), "%"])
    writer.writerow(["summary", "estimated_diverted_mass_kg", report.get("estimated_diverted_mass_kg", 0.0), "kg"])
    writer.writerow(["summary", "estimated_co2e_saved_kg", report.get("estimated_co2e_saved_kg", 0.0), "kg_co2e"])
    writer.writerow(["summary", "avg_ai_confidence_pct", "" if report.get("avg_ai_confidence_pct") is None else report["avg_ai_confidence_pct"], "%"])
    writer.writerow(["summary", "high_confidence_errors", report.get("high_confidence_errors", 0), "items"])
    writer.writerow(["summary", "low_confidence_drops", report.get("low_confidence_drops", 0), "items"])
    writer.writerow(["summary", "peak_hour_taipei", report.get("peak_hour_label") or "", "local_hour"])

    writer.writerow([])
    writer.writerow(["stream", "label", "predicted_count", "deposited_count", "share_pct", "correct_count", "incorrect_count", "accuracy_pct", "clean_mass_kg", "clean_co2e_saved_kg"])
    for row in report.get("streams") or []:
        writer.writerow([
            row["category"],
            row["label"],
            row["predicted_count"],
            row["deposited_count"],
            row["share_pct"],
            row["correct_count"],
            row["incorrect_count"],
            "" if row["accuracy_pct"] is None else row["accuracy_pct"],
            row["estimated_mass_kg"],
            row["estimated_co2e_saved_kg"],
        ])

    writer.writerow([])
    writer.writerow(["confusion_predicted\\deposited", *STANDARD_CATEGORY_SLUGS])
    matrix = report.get("confusion_matrix") or {}
    for pred in STANDARD_CATEGORY_SLUGS:
        row_map = matrix.get(pred) or {}
        writer.writerow([pred, *[row_map.get(dep, 0) for dep in STANDARD_CATEGORY_SLUGS]])

    events = report.get("recent_events") or []
    if events:
        writer.writerow([])
        writer.writerow(["event_id", "station_id", "waste_category", "dropped_in_bin", "confidence", "is_correct_sort", "timestamp"])
        for ev in events:
            writer.writerow([
                ev.get("event_id", ""),
                ev.get("station_id", ""),
                ev.get("waste_category", ""),
                ev.get("dropped_in_bin", ""),
                ev.get("confidence", ""),
                "" if ev.get("is_correct_sort") is None else ev["is_correct_sort"],
                ev.get("timestamp", ""),
            ])

    return buf.getvalue()


def _as_dict(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        return item
    if hasattr(item, "model_dump"):
        return item.model_dump()
    if hasattr(item, "dict"):
        return item.dict()
    raise TypeError(f"Unsupported record type: {type(item)!r}")


def compute_sustainability_metrics(
    analytics: Any,
    stations: Optional[Iterable[Any]] = None,
    recent_events: Optional[Iterable[Any]] = None,
) -> Dict[str, Any]:
    """Compute campus recycling sustainability KPIs from daily analytics and events."""
    raw = _as_dict(analytics)
    breakdown = _as_dict(raw.get("breakdown") or {})
    counts = {slug: max(0, int(breakdown.get(slug) or 0)) for slug in STANDARD_CATEGORY_SLUGS}

    total_items = max(int(raw.get("total_items_today") or 0), sum(counts.values()))
    recyclable_items = counts["plastic"] + counts["paper"] + counts["metal"]
    general_items = counts["general"]

    diversion_rate_pct = (
        round((recyclable_items / total_items) * 100.0, 1) if total_items > 0 else 0.0
    )

    catalog_by_slug = {c["slug"]: c for c in CATEGORY_CATALOG}
    per_stream: Dict[str, Dict[str, Any]] = {}
    total_diverted_mass_kg = 0.0
    total_co2e_saved_kg = 0.0

    for slug in STANDARD_CATEGORY_SLUGS:
        count = counts[slug]
        meta = catalog_by_slug[slug]
        mass_kg = round(count * float(meta["avg_item_mass_kg"]), 3)
        co2e_kg = round(mass_kg * float(meta["co2e_saved_per_kg"]), 3)
        share_pct = round((count / total_items) * 100.0, 1) if total_items > 0 else 0.0

        if slug != "general":
            total_diverted_mass_kg += mass_kg
            total_co2e_saved_kg += co2e_kg

        per_stream[slug] = {
            "category": slug,
            "label": meta["name"],
            "count": count,
            "share_pct": share_pct,
            "estimated_mass_kg": mass_kg,
            "estimated_co2e_saved_kg": co2e_kg,
        }

    events_list = [_as_dict(e) for e in (recent_events or [])]
    confidences: List[float] = []
    explicit_correct = 0
    explicit_total = 0
    mis_sort_by_station: Dict[str, int] = {}

    for ev in events_list:
        conf = ev.get("confidence")
        if isinstance(conf, (int, float)) and not isinstance(conf, bool):
            confidences.append(float(conf))
        correct = ev.get("is_correct_sort")
        if isinstance(correct, bool):
            explicit_total += 1
            if correct:
                explicit_correct += 1
            else:
                sid = str(ev.get("station_id") or "UNKNOWN")
                mis_sort_by_station[sid] = mis_sort_by_station.get(sid, 0) + 1

    avg_confidence = (
        round((sum(confidences) / len(confidences)) * 100.0, 1) if confidences else None
    )
    contamination_rate_pct = (
        round(((explicit_total - explicit_correct) / explicit_total) * 100.0, 1)
        if explicit_total > 0
        else (
            round(100.0 - float(raw["sorting_accuracy_pct"]), 1)
            if raw.get("sorting_accuracy_pct") is not None
            else None
        )
    )

    fleet_summary: Optional[Dict[str, Any]] = None
    if stations is not None:
        health = compute_fleet_sensor_health(stations)
        fleet_summary = {
            "total_stations": health["total_stations"],
            "live_stations": health["live_stations"],
            "total_bins": health["total_bins"],
            "active_tof": health["active_tof"],
            "tof_uptime_pct": health["tof_uptime_pct"],
            "sensor_errors": health["sensor_errors"],
        }

    top_contamination_stations = [
        {"station_id": sid, "mis_sorts": count}
        for sid, count in sorted(mis_sort_by_station.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_items_today": total_items,
        "recyclable_items_today": recyclable_items,
        "general_waste_items_today": general_items,
        "diversion_rate_pct": diversion_rate_pct,
        "sorting_accuracy_pct": raw.get("sorting_accuracy_pct"),
        "contamination_rate_pct": contamination_rate_pct,
        "avg_ai_confidence_pct": avg_confidence,
        "estimated_diverted_mass_kg": round(total_diverted_mass_kg, 3),
        "estimated_co2e_saved_kg": round(total_co2e_saved_kg, 3),
        "streams": per_stream,
        "top_contamination_stations": top_contamination_stations,
        "fleet_summary": fleet_summary,
    }


def render_analytics_csv(
    analytics: Any,
    stations: Optional[Iterable[Any]] = None,
    recent_events: Optional[Iterable[Any]] = None,
) -> str:
    """Serialize daily sustainability analytics and category streams to CSV."""
    metrics = compute_sustainability_metrics(
        analytics=analytics,
        stations=stations,
        recent_events=recent_events,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)

    writer.writerow(["section", "metric", "value", "unit"])
    writer.writerow(["summary", "generated_at", metrics["generated_at"], "iso8601"])
    writer.writerow(["summary", "total_items_today", metrics["total_items_today"], "items"])
    writer.writerow(["summary", "recyclable_items_today", metrics["recyclable_items_today"], "items"])
    writer.writerow(["summary", "general_waste_items_today", metrics["general_waste_items_today"], "items"])
    writer.writerow(["summary", "diversion_rate_pct", metrics["diversion_rate_pct"], "%"])
    writer.writerow(
        [
            "summary",
            "sorting_accuracy_pct",
            "" if metrics["sorting_accuracy_pct"] is None else metrics["sorting_accuracy_pct"],
            "%",
        ]
    )
    writer.writerow(
        [
            "summary",
            "contamination_rate_pct",
            "" if metrics["contamination_rate_pct"] is None else metrics["contamination_rate_pct"],
            "%",
        ]
    )
    writer.writerow(
        [
            "summary",
            "avg_ai_confidence_pct",
            "" if metrics["avg_ai_confidence_pct"] is None else metrics["avg_ai_confidence_pct"],
            "%",
        ]
    )
    writer.writerow(["summary", "estimated_diverted_mass_kg", metrics["estimated_diverted_mass_kg"], "kg"])
    writer.writerow(["summary", "estimated_co2e_saved_kg", metrics["estimated_co2e_saved_kg"], "kg_co2e"])

    writer.writerow([])
    writer.writerow(
        ["stream", "label", "count", "share_pct", "estimated_mass_kg", "estimated_co2e_saved_kg"]
    )
    for slug in STANDARD_CATEGORY_SLUGS:
        row = metrics["streams"][slug]
        writer.writerow(
            [
                row["category"],
                row["label"],
                row["count"],
                row["share_pct"],
                row["estimated_mass_kg"],
                row["estimated_co2e_saved_kg"],
            ]
        )

    if recent_events:
        writer.writerow([])
        writer.writerow(
            [
                "event_id",
                "station_id",
                "waste_category",
                "dropped_in_bin",
                "confidence",
                "is_correct_sort",
                "timestamp",
            ]
        )
        for ev in recent_events:
            ev_d = _as_dict(ev)
            writer.writerow(
                [
                    ev_d.get("event_id", ""),
                    ev_d.get("station_id", ""),
                    ev_d.get("waste_category", ""),
                    ev_d.get("dropped_in_bin", ""),
                    ev_d.get("confidence", ""),
                    ev_d.get("is_correct_sort", ""),
                    ev_d.get("timestamp", ""),
                ]
            )

    return buf.getvalue()


def render_stations_csv(stations: Iterable[Any]) -> str:
    """Serialize live campus station and compartment fill levels to CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "station_id",
            "station_name",
            "location_name",
            "is_online",
            "status_color",
            "max_fill_pct",
            "floor_name",
            "area_name",
            "bin_id",
            "category",
            "fill_percentage",
            "operational_status",
            "reading_source",
            "updated_at",
        ]
    )

    for station in stations:
        raw = _as_dict(station)
        bins = get_station_configured_bins(raw)
        if bins:
            for b in bins:
                writer.writerow(
                    [
                        raw.get("station_id", ""),
                        raw.get("name", ""),
                        raw.get("location_name") or "",
                        raw.get("is_online", False),
                        raw.get("status_color") or "",
                        "" if raw.get("max_fill_pct") is None else raw.get("max_fill_pct"),
                        b.get("_floor_name") or "",
                        b.get("_area_name") or "",
                        b.get("bin_id") or "",
                        b.get("category_slug") or b.get("category_name") or "",
                        "" if b.get("fill_percentage") is None else b.get("fill_percentage"),
                        b.get("operational_status") or "",
                        b.get("reading_source") or "",
                        b.get("updated_at") or raw.get("updated_at") or "",
                    ]
                )
        else:
            fills = _as_dict(raw.get("fill_levels") or {})
            for slug in STANDARD_CATEGORY_SLUGS:
                val = fills.get(slug)
                writer.writerow(
                    [
                        raw.get("station_id", ""),
                        raw.get("name", ""),
                        raw.get("location_name") or "",
                        raw.get("is_online", False),
                        raw.get("status_color") or "",
                        "" if raw.get("max_fill_pct") is None else raw.get("max_fill_pct"),
                        "",
                        "",
                        f"{raw.get('station_id', '')}-{slug}",
                        slug,
                        "" if val is None else val,
                        "",
                        "",
                        raw.get("updated_at") or "",
                    ]
                )

    return buf.getvalue()

