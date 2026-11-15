from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://caninecare:caninecare_local@localhost:5432/caninecare"
    jwt_secret: str = "unsafe-development-secret-change-me"
    jwt_issuer: str = "caninecare-local"
    access_token_minutes: int = 30
    storage_backend: str = "local"
    local_storage_path: str = "../storage"
    max_upload_mb: int = 12
    frontend_origins: str = "http://localhost:3000"
    petface_checkpoint: str = "../model/checkpoints/dog.pt"
    petface_repo_path: str = "../vendor/PetFace"
    petface_device: str = "cpu"
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = ""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    @property
    def origins(self): return [x.strip() for x in self.frontend_origins.split(",") if x.strip()]
settings=Settings()
