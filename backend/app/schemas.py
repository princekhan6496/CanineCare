from datetime import date
from pydantic import BaseModel, Field, ConfigDict, field_validator

class LoginIn(BaseModel):
    email: str
    @field_validator("email")
    @classmethod
    def validate_email(cls,value):
        import re
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",value): raise ValueError("Invalid email address")
        return value.lower()
    password: str = Field(min_length=1, max_length=128)
class RegisterIn(BaseModel):
    email: str
    @field_validator("email")
    @classmethod
    def validate_email(cls,value):
        import re
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",value): raise ValueError("Invalid email address")
        return value.lower()
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=160)
class DogCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    date_of_birth: date | None = None
    birth_date_precision: str = "EXACT"
    sex: str = "UNKNOWN"
    breed: str | None = None
    coat_colour: str | None = None
    physical_markings: str | None = None
    microchip_number: str | None = None
    microchip_issuer: str | None = None
    neutering_status: str = "UNKNOWN"
    neutering_date: date | None = None
    owner_id: str | None = None
    @field_validator("sex")
    @classmethod
    def validate_sex(cls,value):
        if value.upper() not in {"MALE","FEMALE","UNKNOWN"}: raise ValueError("sex must be MALE, FEMALE or UNKNOWN")
        return value.upper()
    @field_validator("birth_date_precision")
    @classmethod
    def validate_birth_precision(cls,value):
        if value.upper() not in {"EXACT","ESTIMATED","UNKNOWN"}: raise ValueError("invalid birth-date precision")
        return value.upper()
    @field_validator("neutering_status")
    @classmethod
    def validate_neutering(cls,value):
        if value.upper() not in {"NEUTERED","NOT_NEUTERED","UNKNOWN"}: raise ValueError("invalid neutering status")
        return value.upper()
class CheckInIn(BaseModel):
    appetite: str | None = None
    activity: str | None = None
    water_intake: str | None = None
    sleep_hours: float | None = Field(default=None, ge=0, le=24)
    symptoms: list[str] = Field(default_factory=list)
    behaviour_changes: list[str] = Field(default_factory=list)
    medication_adherence: str | None = None
    notes: str | None = Field(default=None, max_length=2000)
    @field_validator("appetite")
    @classmethod
    def validate_appetite(cls,value):
        if value is not None and value.upper() not in {"POOR","REDUCED","NORMAL","INCREASED","EXCESSIVE"}: raise ValueError("invalid appetite value")
        return value.upper() if value else value
    @field_validator("activity")
    @classmethod
    def validate_activity(cls,value):
        if value is not None and value.upper() not in {"LOW","NORMAL","HIGH"}: raise ValueError("invalid activity value")
        return value.upper() if value else value
    @field_validator("water_intake")
    @classmethod
    def validate_water(cls,value):
        if value is not None and value.upper() not in {"LOW","NORMAL","HIGH"}: raise ValueError("invalid water intake value")
        return value.upper() if value else value
