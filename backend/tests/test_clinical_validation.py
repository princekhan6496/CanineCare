import pytest
from fastapi import HTTPException
from app.clinical_validation import normalize_vital_payload, validate_record_payload


def test_weight_unit_conversion_and_source():
    result = normalize_vital_payload({'metric': 'weight', 'value': 22.0462, 'unit': 'lb'})
    assert result['metric'] == 'weight_kg'
    assert result['unit'] == 'kg'
    assert result['source'] == 'CLINIC_RECORDED'
    assert result['value'] == pytest.approx(10.0, abs=0.01)


def test_missing_vital_is_not_zero():
    with pytest.raises(HTTPException) as err:
        normalize_vital_payload({'metric': 'weight', 'unit': 'kg'})
    assert err.value.status_code == 422


def test_vital_rejects_nan():
    with pytest.raises(HTTPException):
        normalize_vital_payload({'metric': 'weight', 'value': float('nan'), 'unit': 'kg'})


def test_prescription_requires_dose_route_and_frequency():
    with pytest.raises(HTTPException) as err:
        validate_record_payload('prescriptions', {'medication': 'x'})
    assert err.value.status_code == 422


def test_appointment_date_validation():
    with pytest.raises(HTTPException):
        validate_record_payload('appointments', {'appointment_date': 'tomorrow', 'reason': 'checkup'})
