import time, logging, uuid
from datetime import datetime, timezone
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Job, AnimalImage, Animal
from app.digital_twin import recalculate_twin

logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
log=logging.getLogger("caninecare.worker")

def handle(db,job):
    payload=job.payload or {}
    if job.job_type=="IMAGE_PROCESSING":
        image=db.get(AnimalImage,uuid.UUID(payload.get("image_id")))
        if not image: raise ValueError("Image record not found")
        from pathlib import Path
        from app.core.config import settings
        path=Path(settings.local_storage_path).resolve()/image.storage_key
        if settings.storage_backend.lower()!="local":
            raw=__import__("app.storage",fromlist=["get_storage"]).get_storage().get(image.storage_key)
            import tempfile
            with tempfile.NamedTemporaryFile(suffix=Path(image.storage_key).suffix) as f:
                f.write(raw); f.flush(); path=Path(f.name)
                _process_image(db,job,image,path,payload)
                return
        if not path.is_file(): raise ValueError("Stored image file is missing")
        _process_image(db,job,image,path,payload)
    elif job.job_type=="IDENTITY_SEARCH":
        from app.db import Base
        from app.storage import get_storage
        from app.ai.petface import PetFaceEncoder
        from app.ai.vector_store import search_verified_gallery
        from app.ai.model_registry import register_petface_model
        from PIL import Image
        import io
        sessions=Base.metadata.tables["identity_verification_sessions"]
        sid=uuid.UUID(payload["session_id"])
        row=db.execute(select(sessions).where(sessions.c.id==sid)).mappings().first()
        if not row: raise ValueError("Identity session not found")
        session_payload=dict(row["payload"] or {})
        if not session_payload.get("face_aligned"):
            session_payload.update({"status":"ALIGNMENT_REQUIRED","candidates":[],"note":"Upload a dog-face crop aligned with the official PetFace five-keypoint procedure. Whole-body photos cannot be silently treated as aligned faces."})
            db.execute(sessions.update().where(sessions.c.id==sid).values(payload=session_payload,status="ALIGNMENT_REQUIRED")); return
        raw=get_storage().get(session_payload["storage_key"])
        image=Image.open(io.BytesIO(raw)).convert("RGB")
        encoder=PetFaceEncoder(); embedding=encoder.encode(image,face_aligned=True)
        model_version_id=register_petface_model(db,encoder.checkpoint_sha256)
        image_matches=search_verified_gallery(db,embedding,model_version_id,limit=300)
        grouped={}
        for match in image_matches: grouped.setdefault(str(match["animal_id"]),[]).append(match)
        candidates=[]
        for animal_id,items in grouped.items():
            dog=db.get(Animal,uuid.UUID(animal_id))
            if not dog: continue
            scores=sorted((x["similarity"] for x in items),reverse=True)
            candidates.append({"animal_id":animal_id,"dog_code":dog.dog_code,"name":dog.name,"similarity":round(sum(scores[:3])/min(3,len(scores)),6),"top_image_similarity":round(scores[0],6),"matching_reference_images":len(items),"reference_image_ids":[str(x["image_id"]) for x in items[:3]]})
        candidates.sort(key=lambda x:x["similarity"],reverse=True); candidates=candidates[:10]
        status="HUMAN_REVIEW_REQUIRED" if candidates else "UNKNOWN_DOG"
        session_payload.update({"status":status,"candidates":candidates,"embedding_dimension":len(embedding),"model_version_id":str(model_version_id),"checkpoint_sha256":encoder.checkpoint_sha256,"model":"official_petface_r50","score_type":"raw_cosine_similarity_not_probability","automatic_match":False,"calibrated_threshold_configured":False})
        db.execute(sessions.update().where(sessions.c.id==sid).values(payload=session_payload,status=status))
        matches=Base.metadata.tables["identity_matches"]
        for rank,candidate in enumerate(candidates,1):
            db.execute(matches.insert().values(animal_id=uuid.UUID(candidate["animal_id"]),clinic_id=row["clinic_id"],created_by=row["created_by"],payload={"session_id":str(sid),"rank":rank,"similarity":candidate["similarity"],"score_type":"RAW_COSINE"},status="CANDIDATE"))
    elif job.job_type=="TWIN_RECALCULATION": recalculate_twin(db,payload["animal_id"])
    else: raise ValueError(f"Unsupported job type: {job.job_type}")

def _process_image(db,job,image,path,payload):
    from app.ai.image_quality import assess_image
    quality=assess_image(path)
    if not quality.get("valid"): raise ValueError(quality.get("reason","Image quality validation failed"))
    if image.face_aligned:
        from app.ai.petface import PetFaceEncoder
        from app.ai.vector_store import insert_embedding
        from app.ai.model_registry import register_petface_model
        encoder=PetFaceEncoder(); embedding=encoder.encode(path,face_aligned=True)
        model_version_id=register_petface_model(db,encoder.checkpoint_sha256)
        embedding_id=insert_embedding(db,image.animal_id,image.id,model_version_id,embedding,verified=False)
        image.processing_status="EMBEDDING_PENDING_VERIFICATION"
        job.payload={**payload,"quality":quality,"embedding_id":str(embedding_id),"embedding_dimension":len(embedding),"model_version_id":str(model_version_id),"checkpoint_sha256":encoder.checkpoint_sha256,"identity_status":"PENDING_HUMAN_GALLERY_VERIFICATION","model":"official_petface_r50"}
        return
    detection={"status":"DETECTOR_NOT_RUN","detections":[]}
    try:
        from app.ai.detector import FasterRCNNDogDetector
        detection=FasterRCNNDogDetector().detect(path)
    except Exception as exc:
        detection={"status":"DETECTOR_UNAVAILABLE","detections":[],"detail":str(exc)[:500]}
    image.processing_status="VALIDATED_ALIGNMENT_REQUIRED"
    job.payload={**payload,"quality":quality,"dog_detection":detection,"identity_status":"FACE_ALIGNMENT_REQUIRED","note":"A whole-dog crop is not a PetFace face-aligned input."}

def run_once():
    db=SessionLocal()
    try:
        job=db.scalar(select(Job).where(Job.status=="PENDING").order_by(Job.created_at).with_for_update(skip_locked=True).limit(1))
        if not job:return False
        job.status="PROCESSING"; job.started_at=datetime.now(timezone.utc); job.attempts+=1; db.commit()
        try:
            handle(db,job); job.status="COMPLETED"; job.completed_at=datetime.now(timezone.utc); job.error=None
        except Exception as exc:
            db.rollback(); job=db.get(Job,job.id); job.error=str(exc)[:2000]
            # Missing PetFace model/alignment is a terminal configuration state, not a retry loop.
            if "MODEL_NOT_CONFIGURED" in job.error or "OFFICIAL_PETFACE_SOURCE_MISSING" in job.error or "ALIGNMENT_REQUIRED" in job.error:
                job.status="FAILED"
                image=db.get(AnimalImage,uuid.UUID(job.payload.get("image_id"))) if job.job_type=="IMAGE_PROCESSING" else None
                if image:image.processing_status="MODEL_NOT_CONFIGURED"
                if job.job_type=="IDENTITY_SEARCH":
                    from app.db import Base
                    sessions=Base.metadata.tables["identity_verification_sessions"]
                    sid=uuid.UUID(job.payload.get("session_id"))
                    session_row=db.execute(select(sessions).where(sessions.c.id==sid)).mappings().first()
                    if session_row:
                        sp=dict(session_row["payload"] or {}); sp.update({"status":"MODEL_NOT_CONFIGURED","candidates":[],"error":job.error})
                        db.execute(sessions.update().where(sessions.c.id==sid).values(payload=sp,status="MODEL_NOT_CONFIGURED"))
            else: job.status="PENDING" if job.attempts<job.max_attempts else "FAILED"
        db.commit();return True
    finally:db.close()

def main():
    log.info("CanineCare worker started")
    while True:
        try:
            if not run_once():time.sleep(2)
        except Exception:log.exception("Worker loop error");time.sleep(3)
if __name__=="__main__":main()
