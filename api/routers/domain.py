"""
SortSense Domain Service API Endpoints.

Exposes canonical category catalog, geospatial nearby-station ranking,
fleet ToF sensor health diagnostics, janitor priority dispatch & route planning,
and sustainability analytics / CSV report exports.
"""

from __future__ import annotations

import re
import time
import uuid
from typing import Any, Callable, Dict, Literal, Optional, Tuple
from fastapi import APIRouter, Header, HTTPException, Query, Request, Response, status

from api.db import (
    AuthenticationError,
    AuthorizationError,
    DatabaseUnavailableError,
    RecordNotFoundError,
    ValidationError,
    db,
)
from api.models import JanitorWorkAreaUpdatePayload
from api.services.categories import search_categories
from api.services.dispatch import build_priority_queue, plan_collection_route
from api.services.locator import rank_nearby_stations, recommend_best_station
from api.services.reports import (
    compute_behavior_analytics,
    compute_sustainability_metrics,
    normalize_analytics_range,
    render_analytics_csv,
    render_behavior_analytics_csv,
    render_stations_csv,
)
from api.services.sensor_health import (
    build_diagnostic_alerts,
    compute_fleet_sensor_health,
)


_ALLOWED_PHOTO_TYPES = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
_MAX_PHOTO_BYTES = 5 * 1024 * 1024


def create_domain_router(
    require_admin_client: Callable[..., Any],
    require_staff_context: Optional[Callable[..., Tuple[Any, Dict[str, Any]]]] = None,
) -> APIRouter:
    """Create the FastAPI APIRouter for SortSense domain service endpoints."""
    router = APIRouter()

    @router.get("/catalog/categories")
    def get_catalog_categories(
        query: Optional[str] = Query(default=None, max_length=120),
        category: Optional[str] = Query(default=None, max_length=32),
    ) -> Dict[str, Any]:
        """Return canonical campus sorting guide categories with optional search/filter."""
        items = search_categories(query=query, category=category)
        return {
            "count": len(items),
            "categories": items,
        }

    @router.get("/stations/nearby")
    def get_nearby_stations(
        lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
        lng: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
        category: Optional[str] = Query(default=None, max_length=32),
        query: Optional[str] = Query(default=None, max_length=120),
        only_available: bool = Query(default=False),
        limit: Optional[int] = Query(default=None, ge=1, le=100),
    ) -> Dict[str, Any]:
        """Rank live campus stations by availability, Haversine distance, and category."""
        if (lat is None) != (lng is None):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Both lat and lng must be provided together, or both omitted.",
            )
        try:
            live = db.get_live_status()
        except DatabaseUnavailableError as e:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(e),
            )

        try:
            ranked = rank_nearby_stations(
                live.stations,
                user_lat=lat,
                user_lng=lng,
                category=category,
                query=query,
                only_available=only_available,
                limit=limit,
            )
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e),
            )

        return {
            "count": len(ranked),
            "user_location": [lat, lng] if lat is not None and lng is not None else None,
            "recommended": recommend_best_station(ranked, category=category),
            "stations": ranked,
        }

    @router.get("/dashboard/sensor-health")
    def get_fleet_sensor_health() -> Dict[str, Any]:
        """Compute fleet-wide and per-station ToF sensor health plus diagnostic alerts."""
        try:
            live = db.get_live_status()
        except DatabaseUnavailableError as e:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(e),
            )

        fleet = compute_fleet_sensor_health(live.stations)
        alerts = build_diagnostic_alerts(live.stations)
        return {
            "fleet": fleet,
            "alert_count": len(alerts),
            "alerts": alerts,
        }

    @router.get("/dashboard/priority-queue")
    def get_priority_queue(
        lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
        lng: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
        min_fill_pct: float = Query(default=0.0, ge=0.0, le=100.0),
        include_offline: bool = Query(default=True),
        plan_route: bool = Query(default=True),
        route_min_fill_pct: float = Query(default=60.0, ge=0.0, le=100.0),
    ) -> Dict[str, Any]:
        """Return urgency-ranked janitor pickup queue and optional optimized route."""
        if (lat is None) != (lng is None):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Both lat and lng must be provided together, or both omitted.",
            )
        try:
            live = db.get_live_status()
        except DatabaseUnavailableError as e:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(e),
            )

        origin = (lat, lng) if (lat is not None and lng is not None) else None
        queue = build_priority_queue(
            live.stations,
            origin=origin,
            min_fill_pct=min_fill_pct,
            include_offline=include_offline,
        )
        route = (
            plan_collection_route(
                live.stations,
                start_lat=lat,
                start_lng=lng,
                min_fill_pct=route_min_fill_pct,
            )
            if plan_route
            else None
        )
        return {
            "count": len(queue),
            "critical_station_count": sum(1 for item in queue if item["priority_tier"] == "critical"),
            "warning_station_count": sum(1 for item in queue if item["priority_tier"] == "warning"),
            "queue": queue,
            "collection_route": route,
        }

    @router.get("/dashboard/analytics/sustainability")
    def get_sustainability_report(
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        """Return enriched sustainability metrics (diversion rate, mass, CO2e, AI confidence)."""
        user_client = require_admin_client(authorization, request=request)
        try:
            analytics = db.get_analytics(client=user_client)
            recent = db.get_recent_events(limit=50, client=user_client)
            live = db.get_live_status()
            return compute_sustainability_metrics(
                analytics=analytics,
                stations=live.stations,
                recent_events=recent,
            )
        except AuthenticationError as e:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
        except AuthorizationError as e:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
        except DatabaseUnavailableError as e:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))

    @router.get("/dashboard/analytics/behavior")
    def get_behavior_analytics(
        request: Request,
        range: Literal["today", "7d", "30d", "all"] = Query(default="today"),
        station_id: Optional[str] = Query(default=None, max_length=64),
        authorization: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        """
        Return student waste-sorting behavior analytics (ADMIN only):
        time-windowed sorting accuracy, contamination rate, clean recyclables
        diversion, 4x4 confusion matrix, top mis-sort patterns, and stream accuracy.
        """
        user_client = require_admin_client(authorization, request=request)
        norm_range = normalize_analytics_range(range)
        try:
            events = db.get_events_for_analytics(
                time_range=norm_range,
                station_code=station_id,
                client=user_client,
            )
            return compute_behavior_analytics(
                events=events,
                time_range=norm_range,
                station_id=station_id,
            )
        except AuthenticationError as e:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
        except AuthorizationError as e:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
        except DatabaseUnavailableError as e:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))

    @router.get("/dashboard/analytics/export")
    def export_analytics_report(
        request: Request,
        format: Literal["csv", "json"] = Query(default="csv"),
        scope: Literal["analytics", "stations"] = Query(default="analytics"),
        range: Optional[Literal["today", "7d", "30d", "all"]] = Query(default=None),
        station_id: Optional[str] = Query(default=None, max_length=64),
        authorization: Optional[str] = Header(default=None),
    ):
        """Export behavioral/sustainability analytics or live station fill levels as CSV or JSON."""
        user_client = require_admin_client(authorization, request=request)
        try:
            if scope == "stations":
                live = db.get_live_status()
                if format == "json":
                    return {
                        "scope": "stations",
                        "station_count": len(live.stations),
                        "stations": [s.model_dump() for s in live.stations],
                    }
                csv_body = render_stations_csv(live.stations)
                return Response(
                    content=csv_body,
                    media_type="text/csv; charset=utf-8",
                    headers={
                        "Content-Disposition": 'attachment; filename="sortsense-stations-report.csv"'
                    },
                )

            if range is not None or (station_id and station_id.strip().lower() != "all"):
                norm_range = normalize_analytics_range(range or "today")
                events = db.get_events_for_analytics(
                    time_range=norm_range,
                    station_code=station_id,
                    client=user_client,
                )
                report = compute_behavior_analytics(
                    events=events,
                    time_range=norm_range,
                    station_id=station_id,
                    recent_limit=500,
                )
                if format == "json":
                    return report
                csv_body = render_behavior_analytics_csv(report)
                suffix = f"{norm_range}-{station_id.strip()}" if station_id and station_id.strip().lower() != "all" else norm_range
                return Response(
                    content=csv_body,
                    media_type="text/csv; charset=utf-8",
                    headers={
                        "Content-Disposition": f'attachment; filename="sortsense-behavior-{suffix}.csv"'
                    },
                )

            live = db.get_live_status()
            analytics = db.get_analytics(client=user_client)
            recent = db.get_recent_events(limit=100, client=user_client)
            if format == "json":
                return compute_sustainability_metrics(
                    analytics=analytics,
                    stations=live.stations,
                    recent_events=recent,
                )

            csv_body = render_analytics_csv(
                analytics=analytics,
                stations=live.stations,
                recent_events=recent,
            )
            return Response(
                content=csv_body,
                media_type="text/csv; charset=utf-8",
                headers={
                    "Content-Disposition": 'attachment; filename="sortsense-analytics-report.csv"'
                },
            )
        except AuthenticationError as e:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
        except AuthorizationError as e:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
        except DatabaseUnavailableError as e:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))

    @router.get("/dashboard/staff-stations")
    def get_staff_scoped_stations(
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        """
        Return live stations scoped to the authenticated staff member's work area:
          - ADMIN: all active stations
          - JANITOR (custom assignments): only assigned stations
          - JANITOR (unassigned): ON_CAMPUS stations only (OFF_CAMPUS blocked)
        """
        if require_staff_context is not None:
            user_client, staff_profile = require_staff_context(authorization, request=request)
        else:
            user_client = require_admin_client(authorization, request=request)
            staff_profile = {"user_id": "admin", "role": "ADMIN"}

        try:
            return db.get_staff_scoped_live_status(
                user_id=str(staff_profile.get("user_id") or ""),
                role=str(staff_profile.get("role") or "JANITOR"),
                client=user_client,
            )
        except AuthenticationError as e:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
        except AuthorizationError as e:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
        except DatabaseUnavailableError as e:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))

    @router.get("/admin/janitors")
    def list_admin_janitors(
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        """List all JANITOR profiles with current station work-area assignments (ADMIN only)."""
        user_client = require_admin_client(authorization, request=request)
        try:
            return db.list_janitors_with_areas(client=user_client)
        except AuthenticationError as e:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
        except AuthorizationError as e:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
        except DatabaseUnavailableError as e:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))

    @router.put("/admin/janitors/{user_id}/stations")
    def update_admin_janitor_stations(
        user_id: str,
        payload: JanitorWorkAreaUpdatePayload,
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        """Replace a janitor's assigned station codes atomically (ADMIN only)."""
        user_client = require_admin_client(authorization, request=request)
        try:
            return db.update_janitor_station_assignments(
                janitor_user_id=user_id,
                station_codes=payload.station_codes,
                client=user_client,
            )
        except RecordNotFoundError as e:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
        except ValidationError as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
        except AuthenticationError as e:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
        except AuthorizationError as e:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
        except DatabaseUnavailableError as e:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))

    @router.post("/admin/stations/photo", status_code=status.HTTP_201_CREATED)
    async def upload_admin_station_photo(
        request: Request,
        station_code: str = Query(default="station", max_length=64),
        authorization: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        """Upload a station photo (JPEG/PNG/WebP, max 5 MB) to Supabase Storage (ADMIN only)."""
        user_client = require_admin_client(authorization, request=request)
        content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        ext = _ALLOWED_PHOTO_TYPES.get(content_type)
        if not ext:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported image format. Please upload a JPEG, PNG, or WebP photo.",
            )

        body = await request.body()
        if not body:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded image file is empty.",
            )
        if len(body) > _MAX_PHOTO_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Station photo must be 5 MB or smaller.",
            )

        safe_code = re.sub(r"[^A-Za-z0-9_-]+", "_", station_code.strip()) or "station"
        storage_path = f"stations/{safe_code}/{int(time.time())}-{uuid.uuid4().hex[:8]}.{ext}"

        if db.use_fixtures or user_client is None:
            return {
                "public_url": f"/images/campus-station-placeholder.svg?uploaded={storage_path}",
                "storage_path": storage_path,
            }

        try:
            bucket = user_client.storage.from_("station-photos")
            bucket.upload(
                path=storage_path,
                file=body,
                file_options={"content-type": content_type, "upsert": "true"},
            )
            public_url_res = bucket.get_public_url(storage_path)
            if isinstance(public_url_res, dict):
                public_url = (
                    public_url_res.get("publicUrl")
                    or (public_url_res.get("data") or {}).get("publicUrl")
                    or ""
                )
            else:
                public_url = str(public_url_res or "")
            if not public_url:
                raise RuntimeError("Supabase Storage did not return a public URL.")
            return {"public_url": public_url, "storage_path": storage_path}
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to upload station photo to storage: {e}",
            )

    return router

