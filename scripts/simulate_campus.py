"""
SortSense Campus Telemetry & Waste Drop Event Simulator CLI.

Generates realistic ESP32-S3 Time-of-Flight (ToF) fill-level updates and
AI-verified waste drop events against a local or deployed SortSense FastAPI
backend. Supports deterministic seeding, dry-run validation, overflow testing,
and multi-station campus traffic profiles for live load testing.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

CATEGORIES: Tuple[str, ...] = ("plastic", "paper", "metal", "general")


@dataclass
class StationSimProfile:
    """Traffic and compartment fill-rate profile for a simulated campus station."""

    station_id: str
    name: str
    latitude: float
    longitude: float
    fill_levels: Dict[str, float] = field(
        default_factory=lambda: {"plastic": 20.0, "paper": 25.0, "metal": 15.0, "general": 30.0}
    )
    category_weights: Dict[str, float] = field(
        default_factory=lambda: {"plastic": 0.36, "paper": 0.28, "metal": 0.16, "general": 0.20}
    )
    correct_sort_probability: float = 0.88
    drop_fill_increment_range: Tuple[float, float] = (1.5, 4.8)


DEFAULT_CAMPUS_PROFILES: Tuple[StationSimProfile, ...] = (
    StationSimProfile(
        station_id="ST-001",
        name="Delta Building 1F",
        latitude=24.7956,
        longitude=120.9923,
        fill_levels={"plastic": 42.0, "paper": 58.0, "metal": 22.0, "general": 64.0},
        category_weights={"plastic": 0.40, "paper": 0.25, "metal": 0.15, "general": 0.20},
        correct_sort_probability=0.91,
    ),
    StationSimProfile(
        station_id="ST-002",
        name="Main Library Plaza",
        latitude=24.7949,
        longitude=120.9936,
        fill_levels={"plastic": 28.0, "paper": 71.0, "metal": 18.0, "general": 35.0},
        category_weights={"plastic": 0.26, "paper": 0.46, "metal": 0.10, "general": 0.18},
        correct_sort_probability=0.89,
    ),
    StationSimProfile(
        station_id="ST-003",
        name="Shuimu Student Center",
        latitude=24.7963,
        longitude=120.9917,
        fill_levels={"plastic": 66.0, "paper": 34.0, "metal": 48.0, "general": 74.0},
        category_weights={"plastic": 0.38, "paper": 0.20, "metal": 0.22, "general": 0.20},
        correct_sort_probability=0.84,
    ),
    StationSimProfile(
        station_id="ST-004",
        name="Engineering Hall South",
        latitude=24.7942,
        longitude=120.9945,
        fill_levels={"plastic": 19.0, "paper": 30.0, "metal": 26.0, "general": 24.0},
        category_weights={"plastic": 0.32, "paper": 0.32, "metal": 0.20, "general": 0.16},
        correct_sort_probability=0.90,
    ),
)


def create_default_profiles() -> List[StationSimProfile]:
    """Return fresh mutable copies of the default NTHU campus station profiles."""
    return [
        StationSimProfile(
            station_id=p.station_id,
            name=p.name,
            latitude=p.latitude,
            longitude=p.longitude,
            fill_levels=dict(p.fill_levels),
            category_weights=dict(p.category_weights),
            correct_sort_probability=p.correct_sort_probability,
            drop_fill_increment_range=p.drop_fill_increment_range,
        )
        for p in DEFAULT_CAMPUS_PROFILES
    ]


class CampusTrafficSimulator:
    """Stateful deterministic generator for SortSense telemetry & waste drop payloads."""

    def __init__(
        self,
        profiles: Optional[Sequence[StationSimProfile]] = None,
        seed: Optional[int] = None,
        auto_empty_at_pct: Optional[float] = 98.0,
    ) -> None:
        self.profiles: List[StationSimProfile] = (
            list(profiles) if profiles is not None else create_default_profiles()
        )
        self.rng = random.Random(seed)
        self.auto_empty_at_pct = auto_empty_at_pct
        self.step_counter = 0

    def choose_category(self, profile: StationSimProfile) -> str:
        weights = [max(0.0, float(profile.category_weights.get(c, 0.25))) for c in CATEGORIES]
        if sum(weights) <= 0:
            return self.rng.choice(CATEGORIES)
        return self.rng.choices(CATEGORIES, weights=weights, k=1)[0]

    def generate_drop_event(
        self,
        profile: StationSimProfile,
        timestamp: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Generate a realistic AI-classified waste drop payload and advance fill level."""
        self.step_counter += 1
        predicted = self.choose_category(profile)
        is_correct = self.rng.random() <= profile.correct_sort_probability

        if is_correct:
            dropped = predicted
            confidence = round(self.rng.uniform(0.84, 0.99), 3)
        else:
            wrong_choices = [c for c in CATEGORIES if c != predicted]
            dropped = self.rng.choice(wrong_choices)
            confidence = round(self.rng.uniform(0.62, 0.92), 3)

        lo, hi = profile.drop_fill_increment_range
        delta = self.rng.uniform(lo, hi)
        current = float(profile.fill_levels.get(dropped, 0.0))
        updated = min(100.0, round(current + delta, 1))
        if self.auto_empty_at_pct is not None and updated >= self.auto_empty_at_pct:
            updated = round(self.rng.uniform(2.0, 8.0), 1)
        profile.fill_levels[dropped] = updated

        now = timestamp or datetime.now(timezone.utc)
        idem = f"sim-{profile.station_id}-{self.step_counter}-{int(now.timestamp())}"

        return {
            "station_id": profile.station_id,
            "waste_category": predicted,
            "dropped_in_bin": dropped,
            "confidence": confidence,
            "is_correct_sort": is_correct,
            "idempotency_key": idem,
            "measured_at": now.isoformat(),
        }

    def generate_telemetry_payload(self, profile: StationSimProfile) -> Dict[str, Any]:
        """Generate an ESP32-S3 ToF fill-level payload with tiny sensor jitter."""
        readings: Dict[str, float] = {}
        for cat in CATEGORIES:
            base = float(profile.fill_levels.get(cat, 0.0))
            jitter = self.rng.uniform(-0.4, 0.6)
            readings[cat] = max(0.0, min(100.0, round(base + jitter, 1)))
        return {
            "station_id": profile.station_id,
            "fill_levels": readings,
        }

    def step_round(
        self,
        mode: str = "full",
        timestamp: Optional[datetime] = None,
    ) -> List[Tuple[str, Dict[str, Any]]]:
        """Produce one round of (endpoint_path, json_payload) pairs across all stations."""
        if mode not in ("telemetry", "drops", "full", "dry-run"):
            raise ValueError(f"Unsupported simulation mode: {mode!r}")

        actions: List[Tuple[str, Dict[str, Any]]] = []
        for profile in self.profiles:
            if mode in ("drops", "full", "dry-run"):
                event = self.generate_drop_event(profile, timestamp=timestamp)
                actions.append(("/api/events/log-waste", event))
            if mode in ("telemetry", "full", "dry-run"):
                telemetry = self.generate_telemetry_payload(profile)
                actions.append(("/api/telemetry/fill-levels", telemetry))
        return actions


def post_json(
    base_url: str,
    path: str,
    payload: Dict[str, Any],
    device_key: Optional[str] = None,
    timeout: float = 10.0,
) -> Tuple[int, str]:
    """Send a JSON POST request using Python's stdlib urllib."""
    url = base_url.rstrip("/") + "/" + path.lstrip("/")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if device_key:
        headers["X-Device-Key"] = device_key

    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8", errors="replace")


def run_simulation(
    base_url: str,
    mode: str = "dry-run",
    rounds: int = 3,
    interval_seconds: float = 0.0,
    seed: Optional[int] = None,
    device_key: Optional[str] = None,
    sender: Optional[Callable[[str, str, Dict[str, Any], Optional[str]], Tuple[int, str]]] = None,
) -> Dict[str, Any]:
    """Execute a multi-round simulation and return a summary report."""
    sim = CampusTrafficSimulator(seed=seed)
    http_send = sender or post_json

    total_sent = 0
    total_ok = 0
    total_errors = 0
    records: List[Dict[str, Any]] = []

    for round_idx in range(1, max(1, rounds) + 1):
        actions = sim.step_round(mode=mode)
        for endpoint, payload in actions:
            total_sent += 1
            if mode == "dry-run":
                total_ok += 1
                records.append(
                    {
                        "round": round_idx,
                        "endpoint": endpoint,
                        "status_code": 200,
                        "payload": payload,
                    }
                )
            else:
                code, resp_text = http_send(base_url, endpoint, payload, device_key)
                if 200 <= code < 300:
                    total_ok += 1
                else:
                    total_errors += 1
                records.append(
                    {
                        "round": round_idx,
                        "endpoint": endpoint,
                        "status_code": code,
                        "response": resp_text[:200],
                    }
                )
        if interval_seconds > 0 and round_idx < rounds:
            time.sleep(interval_seconds)

    return {
        "mode": mode,
        "rounds": rounds,
        "total_sent": total_sent,
        "total_ok": total_ok,
        "total_errors": total_errors,
        "records": records,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Simulate SortSense campus ToF telemetry and AI waste drop events."
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Target SortSense FastAPI base URL (default: http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--mode",
        choices=("dry-run", "telemetry", "drops", "full"),
        default="dry-run",
        help="Simulation mode (default: dry-run)",
    )
    parser.add_argument("--rounds", type=int, default=3, help="Number of rounds across all stations")
    parser.add_argument(
        "--interval",
        type=float,
        default=0.0,
        help="Delay in seconds between rounds (default: 0.0)",
    )
    parser.add_argument("--seed", type=int, default=None, help="Optional RNG seed for reproducibility")
    parser.add_argument("--device-key", default=None, help="Optional X-Device-Key header value")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    summary = run_simulation(
        base_url=args.base_url,
        mode=args.mode,
        rounds=args.rounds,
        interval_seconds=args.interval,
        seed=args.seed,
        device_key=args.device_key,
    )
    print(
        json.dumps(
            {
                "mode": summary["mode"],
                "rounds": summary["rounds"],
                "total_sent": summary["total_sent"],
                "total_ok": summary["total_ok"],
                "total_errors": summary["total_errors"],
            },
            indent=2,
        )
    )
    return 0 if summary["total_errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

