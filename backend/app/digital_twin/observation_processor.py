"""Normalize observation provenance without converting missing values to zero."""
from datetime import datetime, timezone


def owner_observation(payload: dict, *, owner_id: str, animal_id: str, observed_at=None) -> dict:
    allowed = {"appetite", "activity", "water_intake", "sleep_hours", "symptoms", "behaviour_changes", "medication_adherence", "notes"}
    result = {k: payload[k] for k in allowed if k in payload and payload[k] is not None}
    result.update({"owner_id": owner_id, "animal_id": animal_id,
                   "source": "OWNER_REPORTED", "observed_at": (observed_at or datetime.now(timezone.utc)).isoformat()})
    return result
