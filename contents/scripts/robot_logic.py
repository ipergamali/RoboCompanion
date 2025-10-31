#!/usr/bin/env python3
"""State manager for the RoboCompanion plasmoid."""
from __future__ import annotations

import argparse
import json
import os
import random
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, Any

STATE_DIR = Path.home() / ".local" / "share" / "robocompanion"
STATE_PATH = STATE_DIR / "state.json"
ENERGY_MIN = 0
ENERGY_MAX = 100
AUTO_WALK_MIN = 8
AUTO_WALK_MAX = 16
MESSAGE_POOL = [
    "Running diagnostics...",
    "I scanned your music taste!",
    "Calibrating curiosity circuits.",
    "Processing incoming photons.",
    "Dreaming of shiny gears.",
]

DEFAULT_STATE = {
    "mood": "happy",
    "mood_text": "Happy \ud83d\ude0a",
    "state": "idle",
    "animation": "robot_idle.gif",
    "position": 0.0,
    "walking": False,
    "energy": 95,
    "last_active": datetime.now(timezone.utc).isoformat(),
    "last_mood_update": datetime.now(timezone.utc).isoformat(),
    "last_state_change": datetime.now(timezone.utc).isoformat(),
    "last_energy_update": datetime.now(timezone.utc).isoformat(),
    "walk_session_end": None,
    "message": "",
    "last_message_update": datetime.now(timezone.utc).isoformat(),
}

MOODS: Dict[str, Dict[str, str]] = {
    "happy": {"text": "Happy \ud83d\ude0a", "animation": "robot_happy.gif"},
    "idle": {"text": "Content \ud83d\ude42", "animation": "robot_idle.gif"},
    "bored": {"text": "Bored \ud83d\ude34", "animation": "robot_bored.gif"},
    "surprised": {"text": "Surprised \ud83d\ude32", "animation": "robot_wave.gif"},
    "sleeping": {"text": "Sleeping mode \ud83d\ude34", "animation": "robot_sleep.gif"},
    "tired": {"text": "Tired \ud83d\ude34", "animation": "robot_sleep.gif"},
    "exploring": {"text": "Exploring \ud83e\udd16", "animation": "robot_walk_right.gif"},
    "overheating": {"text": "Overheating \ud83e\udde8", "animation": "robot_walk_right.gif"},
}


@dataclass
class Context:
    now: datetime
    state: Dict[str, Any]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_state_dir() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def load_state() -> Dict[str, Any]:
    ensure_state_dir()
    if not STATE_PATH.exists():
        return DEFAULT_STATE.copy()
    try:
        with STATE_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return DEFAULT_STATE.copy()
    state = DEFAULT_STATE.copy()
    state.update({k: v for k, v in data.items() if v is not None})
    return state


def save_state(state: Dict[str, Any]) -> None:
    ensure_state_dir()
    tmp_path = STATE_PATH.with_suffix(".tmp")
    with tmp_path.open("w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2)
    tmp_path.replace(STATE_PATH)


def parse_iso(value: str | None) -> datetime:
    if not value:
        return utcnow()
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return utcnow()


def apply_mood(state: Dict[str, Any], mood_key: str, *, update_animation: bool = True) -> None:
    mood = MOODS.get(mood_key, MOODS["happy"])
    state["mood"] = mood_key
    state["mood_text"] = mood["text"]
    if update_animation:
        state["animation"] = mood["animation"]


def set_state(ctx: Context, label: str) -> None:
    ctx.state["state"] = label
    ctx.state["last_state_change"] = ctx.now.isoformat()


def update_energy(ctx: Context) -> None:
    state = ctx.state
    last_update = parse_iso(state.get("last_energy_update"))
    elapsed = (ctx.now - last_update).total_seconds()
    if elapsed < 10:
        return
    energy = float(state.get("energy", 95))
    if state.get("state") == "sleep":
        energy += elapsed * 0.25
    elif state.get("walking"):
        energy -= elapsed * 0.4
    else:
        energy -= elapsed * 0.05
    state["energy"] = round(clamp(energy, ENERGY_MIN, ENERGY_MAX))
    state["last_energy_update"] = ctx.now.isoformat()


def cpu_is_hot() -> bool:
    try:
        load1, *_ = os.getloadavg()
        cores = os.cpu_count() or 1
        return (load1 / cores) > 1.5
    except OSError:
        return False


def maybe_refresh_message(ctx: Context) -> None:
    state = ctx.state
    last_update = parse_iso(state.get("last_message_update"))
    if ctx.now - last_update < timedelta(minutes=10):
        return
    if random.random() < 0.35:
        state["message"] = random.choice(MESSAGE_POOL)
        state["last_message_update"] = ctx.now.isoformat()


def within_sleep_hours(now: datetime) -> bool:
    local = now.astimezone()
    return local.hour >= 23 or local.hour < 6


def maybe_refresh_mood(ctx: Context) -> None:
    state = ctx.state
    last_update = parse_iso(state.get("last_mood_update"))
    if ctx.now - last_update < timedelta(minutes=3):
        return
    state["last_mood_update"] = ctx.now.isoformat()
    if state.get("walking"):
        apply_mood(state, "exploring", update_animation=False)
        return
    choices = ["happy", "idle", "bored", "surprised"]
    apply_mood(state, random.choice(choices))


def maybe_auto_walk(ctx: Context) -> None:
    state = ctx.state
    if state.get("walking"):
        session_end = state.get("walk_session_end")
        if session_end and ctx.now >= parse_iso(session_end):
            state["walking"] = False
            state["walk_session_end"] = None
            apply_mood(state, "idle")
            set_state(ctx, "idle")
        return
    if state.get("energy", 100) < 25:
        return
    last_active = parse_iso(state.get("last_active"))
    if ctx.now - last_active < timedelta(seconds=45):
        return
    if random.random() < 0.25:
        state["walking"] = True
        state["walk_session_end"] = (ctx.now + timedelta(seconds=random.randint(AUTO_WALK_MIN, AUTO_WALK_MAX))).isoformat()
        apply_mood(state, "exploring", update_animation=False)
        set_state(ctx, "wander")


def apply_environment_rules(ctx: Context) -> None:
    state = ctx.state
    last_active = parse_iso(state.get("last_active"))
    inactivity = (ctx.now - last_active).total_seconds()
    if within_sleep_hours(ctx.now) and inactivity > 120:
        state["walking"] = False
        apply_mood(state, "sleeping")
        set_state(ctx, "sleep")
        return
    if cpu_is_hot():
        apply_mood(state, "overheating", update_animation=False)
        state["mood_text"] = MOODS["overheating"]["text"]
        set_state(ctx, "cooldown")
    elif inactivity > 240 and not state.get("walking"):
        apply_mood(state, "bored")
        set_state(ctx, "idle")
    elif not state.get("walking"):
        set_state(ctx, "idle")
    update_energy(ctx)


def handle_event(event: str, ctx: Context) -> None:
    state = ctx.state
    lowered = event.lower()
    if lowered in {"interaction", "wake"}:
        state["last_active"] = ctx.now.isoformat()
        if not state.get("walking"):
            apply_mood(state, "happy")
            set_state(ctx, "idle")
        state["walk_session_end"] = None
    elif lowered == "start_walk":
        state["walking"] = True
        state["last_active"] = ctx.now.isoformat()
        apply_mood(state, "exploring", update_animation=False)
        state.setdefault("animation", "robot_walk_right.gif")
        state["walk_session_end"] = (ctx.now + timedelta(seconds=AUTO_WALK_MAX)).isoformat()
        set_state(ctx, "walk")
    elif lowered == "stop_walk":
        state["walking"] = False
        state["last_active"] = ctx.now.isoformat()
        apply_mood(state, "idle")
        state["walk_session_end"] = None
        set_state(ctx, "idle")
    elif lowered == "sleep":
        state["walking"] = False
        state["walk_session_end"] = None
        apply_mood(state, "tired")
        set_state(ctx, "sleep")
    elif lowered == "wave":
        apply_mood(state, "surprised")
        set_state(ctx, "wave")
    elif lowered.startswith("mood:"):
        custom = lowered.split(":", 1)[1]
        apply_mood(state, custom)
        set_state(ctx, custom)
    state["last_event"] = lowered


def clamp_position(value: float) -> float:
    return max(0.0, float(value))


def build_payload(state: Dict[str, Any]) -> Dict[str, Any]:
    last_active = parse_iso(state.get("last_active"))
    elapsed_ms = max(0, int((utcnow() - last_active).total_seconds() * 1000))
    return {
        "mood": state.get("mood", "happy"),
        "mood_text": state.get("mood_text", MOODS["happy"]["text"]),
        "animation": state.get("animation", "robot_idle.gif"),
        "position": float(state.get("position", 0)),
        "walking": bool(state.get("walking", False)),
        "state": state.get("state", "idle"),
        "energy": int(clamp(float(state.get("energy", 95)), ENERGY_MIN, ENERGY_MAX)),
        "message": state.get("message", ""),
        "last_active": state.get("last_active", utcnow().isoformat()),
        "last_interaction_ms": elapsed_ms,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Drive RoboCompanion behaviour")
    parser.add_argument("--status", action="store_true", help="emit the current state")
    parser.add_argument("--event", type=str, help="notify the engine of an interaction")
    parser.add_argument("--position", type=float, help="update the stored x position")
    parser.add_argument("--nonce", type=str, help="ignored execution nonce")
    args = parser.parse_args()

    ctx = Context(now=utcnow(), state=load_state())

    if args.position is not None:
        ctx.state["position"] = clamp_position(args.position)

    if args.event:
        handle_event(args.event, ctx)

    if args.status:
        maybe_auto_walk(ctx)
        maybe_refresh_mood(ctx)
        apply_environment_rules(ctx)
        maybe_refresh_message(ctx)

    payload = build_payload(ctx.state)
    save_state(ctx.state)
    print(json.dumps(payload))


if __name__ == "__main__":
    main()
