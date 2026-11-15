"""Individualized baselines with explicit insufficient-data states."""
from statistics import mean, pstdev
from typing import Iterable


def calculate_baseline(values: Iterable[float], *, minimum: int = 5, method: str = "mean_stddev_v1") -> dict:
    clean = [float(v) for v in values if v is not None]
    if len(clean) < minimum:
        return {"status": "INSUFFICIENT_DATA", "observations": len(clean), "minimum_required": minimum, "method": method}
    mu = mean(clean)
    sd = pstdev(clean)
    return {"status": "ESTABLISHED", "mean": round(mu, 4), "stddev": round(sd, 4),
            "observations": len(clean), "minimum_required": minimum, "method": method}


def deviation(value: float, baseline: dict, *, threshold: float = 2.0) -> dict | None:
    if baseline.get("status") != "ESTABLISHED" or not baseline.get("stddev"):
        return None
    z = (float(value) - baseline["mean"]) / baseline["stddev"]
    if abs(z) < threshold:
        return None
    return {"z_score": round(z, 3), "severity": "REVIEW", "threshold": threshold}
