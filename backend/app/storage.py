from pathlib import Path
import httpx
from app.core.config import settings

class StorageError(RuntimeError): pass

class LocalStorage:
    def __init__(self): self.root=Path(settings.local_storage_path).resolve()
    def put(self,key,data):
        path=(self.root/key).resolve()
        if self.root not in path.parents: raise StorageError("Unsafe storage key")
        path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(data); return key
    def get(self,key):
        path=(self.root/key).resolve()
        if self.root not in path.parents or not path.is_file(): raise FileNotFoundError(key)
        return path.read_bytes()

class SupabaseStorage:
    def __init__(self):
        if not settings.supabase_url or not settings.supabase_service_role_key or not settings.supabase_storage_bucket:
            raise StorageError("Supabase Storage selected but URL, service role key or bucket is missing")
        self.base=settings.supabase_url.rstrip("/")
        self.headers={"Authorization":f"Bearer {settings.supabase_service_role_key}","apikey":settings.supabase_service_role_key}
        self.bucket=settings.supabase_storage_bucket
    def put(self,key,data):
        url=f"{self.base}/storage/v1/object/{self.bucket}/{key}"
        response=httpx.put(url,content=data,headers={**self.headers,"Content-Type":"application/octet-stream","x-upsert":"false"},timeout=60)
        if response.is_error: raise StorageError(f"Supabase upload failed: {response.status_code}")
        return key
    def get(self,key):
        url=f"{self.base}/storage/v1/object/{self.bucket}/{key}"
        response=httpx.get(url,headers=self.headers,timeout=60)
        if response.is_error: raise StorageError(f"Supabase download failed: {response.status_code}")
        return response.content

def get_storage():
    backend=settings.storage_backend.lower()
    if backend=="local": return LocalStorage()
    if backend=="supabase": return SupabaseStorage()
    raise StorageError(f"Unsupported STORAGE_BACKEND: {backend}")
