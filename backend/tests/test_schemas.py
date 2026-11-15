import pytest
from pydantic import ValidationError
from app.schemas import CheckInIn, DogCreate

def test_checkin_allows_optional_fields():
    row=CheckInIn(appetite="NORMAL")
    assert row.activity is None and row.symptoms==[]

def test_checkin_rejects_sleep_out_of_range():
    with pytest.raises(ValidationError): CheckInIn(sleep_hours=26)

def test_dog_requires_name():
    with pytest.raises(ValidationError): DogCreate(name="")
