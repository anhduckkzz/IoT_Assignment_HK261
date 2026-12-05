"""Bounded current-data contract; history remains explicitly historical."""
from datetime import UTC, datetime
import math


def assess(last_seen_at, broker_connected, max_age_seconds, now=None):
    now = now or datetime.now(UTC)
    age = None
    try:
        observed = datetime.fromisoformat(last_seen_at.replace('Z', '+00:00'))
        if observed.tzinfo is not None:
            age = (now - observed).total_seconds()
    except (AttributeError, TypeError, ValueError):
        pass
    fresh = bool(broker_connected and age is not None and math.isfinite(age) and 0 <= age <= max_age_seconds)
    return {'data_fresh': fresh, 'data_age_seconds': round(age, 3) if age is not None else None,
            'max_age_seconds': max_age_seconds, 'broker_connected': bool(broker_connected),
            'status': 'fresh' if fresh else ('broker_disconnected' if not broker_connected else 'stale_or_missing'),
            'last_seen_at': last_seen_at}


def null_values(value):
    return {key: null_values(item) for key, item in value.items()} if isinstance(value, dict) else None


def current_ai(result, freshness):
    if freshness['data_fresh']:
        return {**result, 'freshness': freshness}
    return {'status': 'unknown', 'event': 'stale_data', 'score': None,
            'message': 'No fresh device telemetry; current AI state is unknown.',
            'freshness': freshness, 'historical': result}
