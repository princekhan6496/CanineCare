import uuid
from datetime import datetime, timezone
from sqlalchemy import String, Boolean, Date, DateTime, ForeignKey, Integer, Text, UniqueConstraint, Float, Index, Table, Column, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base
from pgvector.sqlalchemy import Vector

def now(): return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('OWNER','CLINIC','ADMIN')", name="ck_users_role"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Clinic(Base):
    __tablename__ = "clinics"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), index=True)
    registration_number: Mapped[str | None] = mapped_column(String(100), unique=True)
    phone: Mapped[str | None] = mapped_column(String(40)); email: Mapped[str | None] = mapped_column(String(320))
    address: Mapped[str | None] = mapped_column(Text); city: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str | None] = mapped_column(String(120)); postal_code: Mapped[str | None] = mapped_column(String(20))
    timezone: Mapped[str] = mapped_column(String(80), default="Asia/Kolkata")
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")

class OwnerProfile(Base):
    __tablename__ = "owners"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), unique=True)
    phone: Mapped[str | None] = mapped_column(String(40)); address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(120)); state: Mapped[str | None] = mapped_column(String(120))
    postal_code: Mapped[str | None] = mapped_column(String(20)); preferred_language: Mapped[str] = mapped_column(String(30), default="en")
    verification_status: Mapped[str] = mapped_column(String(30), default="UNVERIFIED")

class Animal(Base):
    __tablename__ = "animals"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    dog_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    date_of_birth: Mapped[object | None] = mapped_column(Date)
    birth_date_precision: Mapped[str] = mapped_column(String(20), default="EXACT")
    sex: Mapped[str] = mapped_column(String(20), default="UNKNOWN")
    breed: Mapped[str | None] = mapped_column(String(120)); coat_colour: Mapped[str | None] = mapped_column(String(120))
    physical_markings: Mapped[str | None] = mapped_column(Text)
    microchip_number: Mapped[str | None] = mapped_column(String(80), unique=True)
    microchip_issuer: Mapped[str | None] = mapped_column(String(100))
    neutering_status: Mapped[str] = mapped_column(String(30), default="UNKNOWN")
    neutering_date: Mapped[object | None] = mapped_column(Date)
    registration_clinic_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("clinics.id"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("animals.id"))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class AnimalOwner(Base):
    __tablename__ = "animal_owners"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    animal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("animals.id"), index=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), index=True)
    relationship_type: Mapped[str] = mapped_column(String(40), default="OWNER")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True)
    verification_status: Mapped[str] = mapped_column(String(30), default="PENDING")
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class OwnerConsent(Base):
    __tablename__ = "owner_consents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(60)); granted: Mapped[bool] = mapped_column(Boolean)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class AnimalImage(Base):
    __tablename__ = "animal_images"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    animal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("animals.id"), index=True)
    clinic_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("clinics.id"), index=True)
    storage_key: Mapped[str] = mapped_column(String(500)); content_type: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64)); capture_angle: Mapped[str | None] = mapped_column(String(40))
    processing_status: Mapped[str] = mapped_column(String(30), default="PENDING")
    face_aligned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class DailyHealthLog(Base):
    __tablename__ = "daily_health_logs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    animal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("animals.id"), index=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    appetite: Mapped[str | None] = mapped_column(String(30)); activity: Mapped[str | None] = mapped_column(String(30))
    water_intake: Mapped[str | None] = mapped_column(String(30)); sleep_hours: Mapped[float | None] = mapped_column(Float)
    symptoms: Mapped[list] = mapped_column(JSONB, default=list); behaviour_changes: Mapped[list] = mapped_column(JSONB, default=list)
    medication_adherence: Mapped[str | None] = mapped_column(String(30)); notes: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(30), default="OWNER_REPORTED")
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class TwinState(Base):
    __tablename__ = "digital_twin_states"
    __table_args__ = (UniqueConstraint("animal_id", "version", name="uq_twin_animal_version"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    animal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("animals.id"), index=True)
    version: Mapped[int] = mapped_column(Integer); state: Mapped[dict] = mapped_column(JSONB)
    data_completeness: Mapped[str] = mapped_column(String(30)); created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_type: Mapped[str] = mapped_column(String(60)); payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True); attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3); error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True)); completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(120)); entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True)); details: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

# Domain-specific tables share a typed envelope. Structured fields live in validated JSONB payloads;
# the table boundary preserves domain separation and clinic/animal scoping.
DOMAIN_TABLES = [
    "appointments", "visits", "clinical_notes", "clinical_observations", "vital_measurements",
    "diagnoses", "animal_conditions", "allergies", "surgeries", "medications", "prescriptions",
    "prescription_items", "medication_administrations", "vaccines", "vaccination_records",
    "lab_orders", "lab_results", "lab_result_parameters", "imaging_orders", "imaging_files",
    "imaging_reports", "activity_history", "health_baselines", "anomaly_events",
    "health_predictions", "treatment_responses", "record_access_grants", "model_versions",
    "identity_matches", "identity_verification_sessions", "animal_identifiers", "clinic_members",
    "notification_logs", "twin_state_history", "owner_addresses", "appointment_reminders",
    "daily_food_logs", "breeds", "coat_colours"
]
for table_name in DOMAIN_TABLES:
    Table(table_name, Base.metadata,
        Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        Column("animal_id", UUID(as_uuid=True), ForeignKey("animals.id"), nullable=True, index=True),
        Column("clinic_id", UUID(as_uuid=True), ForeignKey("clinics.id"), nullable=True, index=True),
        Column("created_by", UUID(as_uuid=True), ForeignKey("users.id"), nullable=True),
        Column("payload", JSONB, nullable=False, default=dict),
        Column("status", String(30), nullable=False, default="ACTIVE"),
        Column("created_at", DateTime(timezone=True), nullable=False, default=now),
    )

# PetFace output dimension is model-version-specific. pgvector's unconstrained VECTOR column
# stores the checkpoint's real dimension without guessing it during schema design.
Table("animal_embeddings", Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
    Column("animal_id", UUID(as_uuid=True), ForeignKey("animals.id"), nullable=False, index=True),
    Column("animal_image_id", UUID(as_uuid=True), ForeignKey("animal_images.id"), nullable=False),
    Column("model_version_id", UUID(as_uuid=True), ForeignKey("model_versions.id"), nullable=True),
    Column("embedding", Vector(), nullable=False),
    Column("embedding_dimension", Integer, nullable=False),
    Column("verified", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=now),
)
