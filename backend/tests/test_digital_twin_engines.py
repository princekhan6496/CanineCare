from app.digital_twin.baseline_engine import calculate_baseline, deviation
from app.digital_twin.forecasting import linear_projection
from app.digital_twin.observation_processor import owner_observation


def test_baseline_requires_sufficient_individual_history():
    assert calculate_baseline([10, 11, 12, 13])['status'] == 'INSUFFICIENT_DATA'
    baseline = calculate_baseline([10, 11, 12, 13, 14])
    assert baseline['status'] == 'ESTABLISHED'
    assert baseline['observations'] == 5


def test_deviation_only_when_baseline_is_usable():
    assert deviation(100, {'status': 'INSUFFICIENT_DATA'}) is None
    baseline = calculate_baseline([10, 11, 12, 13, 14])
    assert deviation(100, baseline)['severity'] == 'REVIEW'


def test_forecast_is_trend_not_clinical_prediction():
    assert linear_projection([(0, 10), (1, 11)])['status'] == 'INSUFFICIENT_DATA'
    result = linear_projection([(0, 10), (1, 11), (2, 12), (3, 13), (4, 14)])
    assert result['status'] == 'TREND_PROJECTION_NOT_CLINICAL_FORECAST'
    assert result['slope_per_day'] == 1.0


def test_owner_observation_preserves_provenance_and_missing_values():
    row = owner_observation({'appetite': 'NORMAL', 'sleep_hours': None, 'notes': 'ok'}, owner_id='o', animal_id='a')
    assert row['source'] == 'OWNER_REPORTED'
    assert 'sleep_hours' not in row
    assert row['animal_id'] == 'a'
