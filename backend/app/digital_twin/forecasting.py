"""Transparent ordinary-least-squares trend projections; not clinical advice."""
from statistics import mean


def linear_projection(points, horizon_days: int = 7, minimum: int = 5):
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < minimum:
        return {"status": "INSUFFICIENT_DATA", "observations": len(pts), "minimum_required": minimum}
    xm, ym = mean(x for x, _ in pts), mean(y for _, y in pts)
    denom = sum((x - xm) ** 2 for x, _ in pts)
    if denom <= 0:
        return {"status": "INSUFFICIENT_TIME_VARIATION", "observations": len(pts)}
    slope = sum((x - xm) * (y - ym) for x, y in pts) / denom
    return {"status": "TREND_PROJECTION_NOT_CLINICAL_FORECAST", "method": "ordinary_least_squares",
            "slope_per_day": round(slope, 5), "projected_value": round(ym + slope * (max(x for x, _ in pts) + horizon_days - xm), 4),
            "horizon_days": horizon_days, "observations": len(pts)}
