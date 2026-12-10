"""Persisted paper-session authorization, with readiness before the trading clock."""
import math
from uuid import uuid4
from demo_market import timestamp

MARKET_SECONDS = 900
INITIALIZATION_TIMEOUT = 1200
READY_TIMEOUT = 1200
MIN_MINUTES = 45
MAX_MINUTES = 2880
STEP_MINUTES = 15


def validate_duration(minutes):
    if type(minutes) is not int or not MIN_MINUTES <= minutes <= MAX_MINUTES or minutes % STEP_MINUTES:
        raise ValueError("Choose 45 minutes to 48 hours in 15-minute increments")


def authorize(minutes, now):
    validate_duration(minutes)
    return dict(authorization_id=uuid4().hex, phase="initializing", duration=minutes*60, authorized_at=now,
                deadline=now+INITIALIZATION_TIMEOUT, scheduled=None, start=None, end=None)


def next_market(now):
    return (int(now)//MARKET_SECONDS+1)*MARKET_SECONDS


def fresh_snapshot(snapshot, now):
    try:
        age=now-timestamp(snapshot["timestamp"])
        return math.isfinite(age) and 0<=age<=10
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def fresh_windows(snapshot, now):
    if not fresh_snapshot(snapshot, now):
        return set()
    starts=set()
    for market in snapshot.get("kalshi_markets", ()):
        try:
            opened, closed = (timestamp(market[key]) for key in ("open_time","close_time"))
            if (closed-opened==MARKET_SECONDS and opened<=now<closed and opened%MARKET_SECONDS==0
                    and market.get("status") in (None,"active","open") and market.get("ticker")):
                starts.add(opened)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return starts


def advance(window, now, *, model_ready=False, snapshot=None):
    phase=window["phase"]
    if phase in ("initializing","ready") and now>=window["deadline"]:
        return dict(window,phase="failed",failure="Initialization timed out" if phase=="initializing" else "Eligible market opening timed out")
    if phase=="active" and now>=window["end"]:
        return dict(window,phase="finished",finished_at=window["end"])
    if phase not in ("initializing","ready") or not model_ready:
        return window
    starts=fresh_windows(snapshot,now)
    if phase=="initializing" and starts:
        return dict(window,phase="ready",scheduled=next_market(now),deadline=now+READY_TIMEOUT)
    if phase=="ready" and now>=window["scheduled"]:
        start=window["scheduled"]
        if start in starts and now-start<=15:
            return dict(window,phase="active",start=start,end=start+window["duration"])
        if now-start>15:
            return dict(window,scheduled=next_market(now))
    return window


def status(window, now, positions=False):
    if not window:
        return None
    phase=window["phase"]
    if phase=="active" and now>=window["end"]:
        phase="finished"
    if phase in ("finished","stopped","failed") and positions:
        phase="stopping"
    remaining=(window["duration"] if phase in ("initializing","ready") else
               max(0,math.ceil(window["end"]-now)) if phase=="active" else 0)
    return dict(authorization_id=window.get("authorization_id"), phase=phase, server_time=now, duration=window["duration"], scheduled_start=window["scheduled"],
                actual_start=window["start"], expires=window["end"], remaining=remaining,
                market_index=int((now-window["start"])//900)+1 if phase=="active" else None,
                markets=window["duration"]//900, failure=window.get("failure"),
                finished_at=window.get("finished_at",window["end"] if phase=="finished" else None))
