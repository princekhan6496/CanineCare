import hashlib, uuid, mimetypes
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import select, or_, text
from app.core.config import settings
from app.db import get_db
from app.models import User, Clinic, OwnerProfile, Animal, AnimalOwner, AnimalImage, DailyHealthLog, AuditLog, TwinState, Job, DOMAIN_TABLES
from app.schemas import LoginIn, RegisterIn, DogCreate, CheckInIn
from app.security import hash_password, verify_password, issue_token, current_user, require_roles
from app.digital_twin import recalculate_twin
from app.storage import get_storage, StorageError
from app.clinical_validation import normalize_vital_payload, validate_record_payload

app = FastAPI(title="CanineCare — Veterinary & Clinical Digital Twin Platform", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.get("/health")
def health(): return {"status":"ok","service":"caninecare-api","version":"1.0.0"}

@app.post("/api/v1/auth/register")
def register(data: RegisterIn, db: Session=Depends(get_db)):
    if db.scalar(select(User).where(User.email==data.email.lower())): raise HTTPException(409,"Email already registered")
    user=User(email=data.email.lower(),password_hash=hash_password(data.password),full_name=data.full_name,role="OWNER")
    db.add(user); db.flush(); db.add(OwnerProfile(user_id=user.id)); db.commit(); db.refresh(user)
    return token_response(user)

def token_response(user):
    return {"access_token":issue_token(user),"token_type":"bearer","expires_in_minutes":settings.access_token_minutes,"user":{"id":str(user.id),"email":user.email,"role":user.role,"full_name":user.full_name}}

@app.post("/api/v1/auth/login")
def login(data: LoginIn, db: Session=Depends(get_db)):
    user=db.scalar(select(User).where(User.email==data.email.lower()))
    if not user or not user.is_active or not verify_password(data.password,user.password_hash): raise HTTPException(401,"Invalid email or password")
    return token_response(user)

@app.post("/api/v1/auth/refresh")
def refresh(user: User=Depends(current_user)): return token_response(user)
@app.post("/api/v1/auth/logout")
def logout(user: User=Depends(current_user)): return {"logged_out":True,"note":"Discard the bearer token in the client."}
@app.get("/api/v1/auth/me")
def me(user: User=Depends(current_user)): return {"id":str(user.id),"email":user.email,"role":user.role,"full_name":user.full_name}

@app.get("/api/v1/dashboard")
def dashboard(db:Session=Depends(get_db),user:User=Depends(current_user)):
    dogs_stmt=select(Animal).where(Animal.status!="MERGED")
    if user.role=="OWNER": dogs_stmt=dogs_stmt.where(Animal.id.in_(select(AnimalOwner.animal_id).where(AnimalOwner.owner_id==user.id,AnimalOwner.valid_until.is_(None),AnimalOwner.verification_status.in_(["VERIFIED","DEMO_VERIFIED"]))))
    elif user.role=="CLINIC": dogs_stmt=dogs_stmt.where(Animal.registration_clinic_id==clinic_for_user(db,user))
    dogs=db.scalars(dogs_stmt.limit(100)).all()
    counts={"dogs":len(dogs),"appointments":0,"pending_jobs":0}
    if user.role in ("CLINIC","ADMIN"):
        from sqlalchemy import func
        appointments=domain_table("appointments"); jobs=Job
        appt_stmt=select(func.count()).select_from(appointments).where(appointments.c.status=="SCHEDULED")
        job_stmt=select(func.count()).select_from(jobs).where(jobs.status.in_(["PENDING","PROCESSING"]))
        if user.role=="CLINIC":
            clinic_id=clinic_for_user(db,user); appt_stmt=appt_stmt.where(appointments.c.clinic_id==clinic_id); job_stmt=job_stmt.where(jobs.created_by==user.id)
        counts["appointments"]=db.scalar(appt_stmt) or 0; counts["pending_jobs"]=db.scalar(job_stmt) or 0
    return {"role":user.role,"counts":counts,"dogs":[dog_out(d) for d in dogs[:8]],"demo_data_notice":"Seeded sample records are marked as demo data."}

def clinic_for_user(db,user):
    if user.role!="CLINIC": return None
    t=domain_table("clinic_members")
    row=db.execute(select(t.c.clinic_id).where(t.c.created_by==user.id,t.c.status=="ACTIVE").limit(1)).first()
    if not row: raise HTTPException(403,"Clinic account is not assigned to an active clinic. Ask Platform Admin to assign it.")
    return row[0]

def clinic_has_grant(db,animal_id,target_clinic_id,resource):
    from sqlalchemy import exists
    grants=domain_table("record_access_grants")
    condition=select(grants.c.id).where(grants.c.animal_id==animal_id,grants.c.status=="ACTIVE",grants.c.payload["target_clinic_id"].as_string()==str(target_clinic_id),grants.c.payload["resources"].contains([resource]))
    return db.scalar(select(exists(condition))) is True

def ensure_clinic_dog_access(db,user,dog,resource):
    if user.role=="CLINIC" and dog.registration_clinic_id not in (None,clinic_for_user(db,user)) and not clinic_has_grant(db,dog.id,clinic_for_user(db,user),resource):
        raise HTTPException(403,f"This dog's {resource} are not shared with your clinic")

def dog_out(d):
    from datetime import date
    age_years=None
    if d.date_of_birth:
        today=date.today(); age_years=today.year-d.date_of_birth.year-((today.month,today.day)<(d.date_of_birth.month,d.date_of_birth.day))
    return {"id":str(d.id),"dog_code":d.dog_code,"name":d.name,"date_of_birth":d.date_of_birth.isoformat() if d.date_of_birth else None,"age_years":age_years,"sex":d.sex,"breed":d.breed,"coat_colour":d.coat_colour,"physical_markings":d.physical_markings,"microchip_number":d.microchip_number,"neutering_status":d.neutering_status,"status":d.status,"merged_into_id":str(d.merged_into_id) if d.merged_into_id else None,"is_demo":d.is_demo}

def ensure_dog_access(db,user,dog_id,clinic_required=False):
    try: dog_id=uuid.UUID(str(dog_id))
    except (ValueError,TypeError): raise HTTPException(404,"Dog not found")
    dog=db.get(Animal,dog_id)
    if not dog: raise HTTPException(404,"Dog not found")
    if dog.status=="MERGED" and dog.merged_into_id: raise HTTPException(409,detail={"message":"This Global Dog ID was merged into another profile","canonical_dog_id":str(dog.merged_into_id)})
    if user.role=="OWNER":
        link=db.scalar(select(AnimalOwner).where(AnimalOwner.animal_id==dog.id,AnimalOwner.owner_id==user.id,AnimalOwner.valid_until.is_(None),AnimalOwner.verification_status.in_(["VERIFIED","DEMO_VERIFIED"])))
        if not link: raise HTTPException(403,"Dog is not linked to this owner")
    return dog

def owner_consent_granted(db,owner_id,purpose):
    from app.models import OwnerConsent
    row=db.scalar(select(OwnerConsent).where(OwnerConsent.owner_id==owner_id,OwnerConsent.purpose==purpose).order_by(OwnerConsent.recorded_at.desc()).limit(1))
    return bool(row and row.granted)

@app.get("/api/v1/dogs")
def search_dogs(q:str="",limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0),db:Session=Depends(get_db),user:User=Depends(current_user)):
    stmt=select(Animal).where(Animal.status!="MERGED")
    if q: stmt=stmt.where(or_(Animal.name.ilike(f"%{q}%"),Animal.dog_code.ilike(f"%{q}%"),Animal.microchip_number==q,Animal.id.in_(select(AnimalOwner.animal_id).where(AnimalOwner.owner_id.in_(select(OwnerProfile.user_id).where(OwnerProfile.phone.ilike(f"%{q}%")))))))
    if user.role=="OWNER": stmt=stmt.where(Animal.id.in_(select(AnimalOwner.animal_id).where(AnimalOwner.owner_id==user.id,AnimalOwner.valid_until.is_(None),AnimalOwner.verification_status.in_(["VERIFIED","DEMO_VERIFIED"]))))
    rows=db.scalars(stmt.order_by(Animal.created_at.desc()).offset(offset).limit(limit)).all()
    return {"items":[dog_out(x) for x in rows],"limit":limit,"offset":offset}

@app.post("/api/v1/dogs")
def create_dog(data:DogCreate,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    if data.microchip_number and db.scalar(select(Animal).where(Animal.microchip_number==data.microchip_number)): raise HTTPException(409,"Microchip already belongs to a registered dog. Search the global registry instead.")
    dog=Animal(dog_code=f"CC-{uuid.uuid4().hex[:10].upper()}",name=data.name,date_of_birth=data.date_of_birth,birth_date_precision=data.birth_date_precision,sex=data.sex,breed=data.breed,coat_colour=data.coat_colour,physical_markings=data.physical_markings,microchip_number=data.microchip_number or None,microchip_issuer=data.microchip_issuer,neutering_status=data.neutering_status,neutering_date=data.neutering_date,registration_clinic_id=clinic_for_user(db,user) if user.role=="CLINIC" else None,created_by=user.id,is_demo=False)
    db.add(dog); db.flush()
    if data.owner_id:
        try: owner_id=uuid.UUID(data.owner_id)
        except ValueError: raise HTTPException(400,"Valid owner account required")
        owner=db.get(User,owner_id)
        if not owner or owner.role!="OWNER": raise HTTPException(400,"Valid owner account required")
        db.add(AnimalOwner(animal_id=dog.id,owner_id=owner.id,verification_status="PENDING"))
    db.add(AuditLog(actor_id=user.id,action="DOG_REGISTERED",entity_type="ANIMAL",entity_id=dog.id)); db.commit(); db.refresh(dog)
    return dog_out(dog)

@app.get("/api/v1/dogs/{animal_id}")
def get_dog(animal_id:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    return dog_out(ensure_dog_access(db,user,animal_id))

@app.patch("/api/v1/dogs/{animal_id}")
def update_dog(animal_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    dog=ensure_dog_access(db,user,animal_id)
    allowed={"name","date_of_birth","birth_date_precision","sex","breed","coat_colour","physical_markings","microchip_issuer","neutering_status","neutering_date","status"}
    for k,v in data.items():
        if k in allowed: setattr(dog,k,v)
    db.add(AuditLog(actor_id=user.id,action="DOG_UPDATED",entity_type="ANIMAL",entity_id=dog.id,details={"fields":list(data)})); db.commit(); return dog_out(dog)

@app.get("/api/v1/clinics/public")
def public_clinics(db:Session=Depends(get_db),user:User=Depends(current_user)):
    return [{"id":str(x.id),"name":x.name,"city":x.city,"state":x.state} for x in db.scalars(select(Clinic).where(Clinic.status=="ACTIVE").order_by(Clinic.name)).all()]

@app.get("/api/v1/owners")
def owners(q:str="",db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    stmt=select(User).where(User.role=="OWNER")
    if user.role=="CLINIC":
        clinic_id=clinic_for_user(db,user)
        stmt=stmt.where(User.id.in_(select(AnimalOwner.owner_id).join(Animal,AnimalOwner.animal_id==Animal.id).where(Animal.registration_clinic_id==clinic_id,AnimalOwner.valid_until.is_(None))))
    if q: stmt=stmt.where(or_(User.full_name.ilike(f"%{q}%"),User.email.ilike(f"%{q}%")))
    return [{"id":str(x.id),"name":x.full_name,"email":x.email} for x in db.scalars(stmt.limit(50)).all()]

@app.post("/api/v1/dogs/{animal_id}/owners")
def link_owner(animal_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    dog=ensure_dog_access(db,user,animal_id)
    if user.role=="CLINIC" and dog.registration_clinic_id not in (None,clinic_for_user(db,user)) and not clinic_has_grant(db,dog.id,clinic_for_user(db,user),"ownership_management"):
        raise HTTPException(403,"Ownership changes require a source-clinic relationship or explicit ownership-management grant")
    try: owner_id=uuid.UUID(data.get("owner_id"))
    except (ValueError,TypeError): raise HTTPException(400,"Valid owner account required")
    owner=db.get(User,owner_id)
    if not owner or owner.role!="OWNER": raise HTTPException(400,"Valid owner account required")
    existing=db.scalar(select(AnimalOwner).where(AnimalOwner.animal_id==dog.id,AnimalOwner.owner_id==owner.id,AnimalOwner.valid_until.is_(None)))
    if existing: return {"relationship_id":str(existing.id),"status":"already_linked"}
    row=AnimalOwner(animal_id=dog.id,owner_id=owner.id,relationship_type=data.get("relationship_type","OWNER"),is_primary=bool(data.get("is_primary",False)),verification_status="PENDING")
    db.add(row); db.add(AuditLog(actor_id=user.id,action="OWNER_LINK_REQUESTED",entity_type="ANIMAL",entity_id=dog.id,details={"owner_id":str(owner.id)})); db.commit(); db.refresh(row); return {"relationship_id":str(row.id),"status":"pending_verification"}

ALLOWED_IMAGE_TYPES={"image/jpeg":".jpg","image/png":".png","image/webp":".webp"}
async def store_image(animal_id,file,user,db,angle=None,face_aligned=False):
    dog=ensure_dog_access(db,user,animal_id)
    if user.role=="OWNER" and not owner_consent_granted(db,user.id,"IMAGE_PROCESSING"):
        raise HTTPException(403,"Enable IMAGE_PROCESSING consent in Settings before uploading owner photographs")
    if user.role=="CLINIC" and face_aligned:
        linked=db.scalars(select(AnimalOwner.owner_id).where(AnimalOwner.animal_id==dog.id,AnimalOwner.valid_until.is_(None),AnimalOwner.verification_status.in_(["VERIFIED","DEMO_VERIFIED"]))).all()
        if linked and not all(owner_consent_granted(db,oid,"IMAGE_PROCESSING") for oid in linked):
            raise HTTPException(403,"The linked owner has not granted IMAGE_PROCESSING consent for PetFace enrollment")
    if file.content_type not in ALLOWED_IMAGE_TYPES: raise HTTPException(415,"Only JPEG, PNG and WebP images are accepted")
    raw=await file.read(settings.max_upload_mb*1024*1024+1)
    if len(raw)>settings.max_upload_mb*1024*1024: raise HTTPException(413,"Image exceeds upload limit")
    valid_signature=(file.content_type=="image/jpeg" and raw.startswith(b"\xff\xd8\xff")) or (file.content_type=="image/png" and raw.startswith(b"\x89PNG\r\n\x1a\n")) or (file.content_type=="image/webp" and raw.startswith(b"RIFF") and raw[8:12]==b"WEBP")
    if not valid_signature: raise HTTPException(400,"Image signature is invalid for the declared content type")
    digest=hashlib.sha256(raw).hexdigest()
    if db.scalar(select(AnimalImage).where(AnimalImage.animal_id==dog.id,AnimalImage.sha256==digest)): raise HTTPException(409,"This image is already registered for this dog")
    key=f"animals/{dog.id}/{uuid.uuid4().hex}{ALLOWED_IMAGE_TYPES[file.content_type]}"
    try: get_storage().put(key,raw)
    except StorageError as exc: raise HTTPException(503,str(exc))
    image=AnimalImage(animal_id=dog.id,clinic_id=clinic_for_user(db,user) if user.role=="CLINIC" else None,storage_key=key,content_type=file.content_type,sha256=digest,capture_angle=angle,processing_status="QUEUED",face_aligned=face_aligned)
    db.add(image); db.flush(); job=Job(job_type="IMAGE_PROCESSING",payload={"image_id":str(image.id),"animal_id":str(dog.id)},created_by=user.id); db.add(job)
    db.add(AuditLog(actor_id=user.id,action="DOG_IMAGE_UPLOADED",entity_type="ANIMAL_IMAGE",entity_id=image.id)); db.commit(); db.refresh(image)
    return {"image_id":str(image.id),"job_id":str(job.id),"processing_status":image.processing_status,"sha256":digest,"face_aligned":face_aligned,"message":"Stored and queued. If marked pre-aligned, the worker uses the configured official PetFace backbone; embedding enrollment remains unverified until clinic review."}

@app.post("/api/v1/dogs/{animal_id}/images")
async def upload_image(animal_id:str,file:UploadFile=File(...),capture_angle:str|None=Form(None),face_aligned:bool=Form(False),db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN","OWNER"))): return await store_image(animal_id,file,user,db,capture_angle,face_aligned)
@app.post("/api/v1/dogs/{animal_id}/clinical-files")
async def upload_clinical_file(animal_id:str,resource:str=Form(...),file:UploadFile=File(...),description:str=Form(""),owner_visible:bool=Form(False),db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    dog=ensure_dog_access(db,user,animal_id)
    if resource not in {"lab_results","imaging_files"}: raise HTTPException(422,"File resource must be lab_results or imaging_files")
    allowed={"application/pdf":".pdf","image/jpeg":".jpg","image/png":".png","image/webp":".webp"}
    if file.content_type not in allowed: raise HTTPException(415,"Only PDF, JPEG, PNG and WebP files are accepted")
    raw=await file.read(20*1024*1024+1)
    if len(raw)>20*1024*1024: raise HTTPException(413,"Clinical file exceeds 20 MB")
    signatures={"application/pdf":raw.startswith(b"%PDF-"),"image/jpeg":raw.startswith(b"\xff\xd8\xff"),"image/png":raw.startswith(b"\x89PNG\r\n\x1a\n"),"image/webp":raw.startswith(b"RIFF") and raw[8:12]==b"WEBP"}
    if not signatures[file.content_type]: raise HTTPException(400,"File signature does not match its content type")
    key=f"clinical/{dog.id}/{uuid.uuid4().hex}{allowed[file.content_type]}"
    try: get_storage().put(key,raw)
    except StorageError as exc: raise HTTPException(503,str(exc))
    if owner_visible:
        linked_owners=db.scalars(select(AnimalOwner.owner_id).where(AnimalOwner.animal_id==dog.id,AnimalOwner.valid_until.is_(None))).all()
        if not linked_owners or not all(owner_consent_granted(db,oid,"CLINICAL_RECORD_SHARING") for oid in linked_owners): raise HTTPException(403,"The linked owner has not granted CLINICAL_RECORD_SHARING consent")
    t=domain_table(resource); payload={"file_name":file.filename,"storage_key":key,"content_type":file.content_type,"size_bytes":len(raw),"description":description,"owner_visible":owner_visible}
    rid=db.execute(t.insert().values(animal_id=dog.id,clinic_id=clinic_for_user(db,user) if user.role=="CLINIC" else None,created_by=user.id,payload=payload,status="UPLOADED").returning(t.c.id)).scalar_one()
    db.add(AuditLog(actor_id=user.id,action="CLINICAL_FILE_UPLOADED",entity_type=resource.upper(),entity_id=rid)); db.commit()
    return {"id":str(rid),"resource":resource,"file_name":file.filename,"status":"UPLOADED"}

@app.get("/api/v1/clinical-files/{resource}/{record_id}")
def get_clinical_file(resource:str,record_id:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    from fastapi.responses import Response
    if resource not in {"lab_results","imaging_files"}: raise HTTPException(404,"Clinical file not found")
    try: rid=uuid.UUID(record_id)
    except ValueError: raise HTTPException(404,"Clinical file not found")
    t=domain_table(resource); row=db.execute(select(t).where(t.c.id==rid)).mappings().first()
    if not row: raise HTTPException(404,"Clinical file not found")
    dog=ensure_dog_access(db,user,row["animal_id"])
    if user.role=="CLINIC" and row["clinic_id"]!=clinic_for_user(db,user) and not clinic_has_grant(db,dog.id,clinic_for_user(db,user),resource): raise HTTPException(403,"Clinical file is not shared with this clinic")
    if user.role=="OWNER" and not (row["payload"] or {}).get("owner_visible",False): raise HTTPException(403,"This clinical file has not been shared with the owner")
    key=(row["payload"] or {}).get("storage_key")
    if not key: raise HTTPException(404,"Clinical file not found")
    try: content=get_storage().get(key)
    except (StorageError,FileNotFoundError) as exc: raise HTTPException(404,"Clinical file not found") from exc
    return Response(content=content,media_type=(row["payload"] or {}).get("content_type","application/octet-stream"),headers={"Content-Disposition":f'inline; filename="{Path(key).name}"'})

@app.get("/api/v1/dogs/{animal_id}/images")
def list_images(animal_id:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    dog=ensure_dog_access(db,user,animal_id)
    stmt=select(AnimalImage).where(AnimalImage.animal_id==dog.id)
    if user.role=="CLINIC":
        from sqlalchemy import exists, or_
        clinic_id=clinic_for_user(db,user); grants=domain_table("record_access_grants")
        shared=exists(select(grants.c.id).where(grants.c.animal_id==AnimalImage.animal_id,grants.c.clinic_id==AnimalImage.clinic_id,grants.c.status=="ACTIVE",grants.c.payload["target_clinic_id"].as_string()==str(clinic_id),grants.c.payload["resources"].contains(["images"])))
        stmt=stmt.where(or_(AnimalImage.clinic_id==clinic_id,shared))
    return [{"id":str(x.id),"content_type":x.content_type,"processing_status":x.processing_status,"capture_angle":x.capture_angle,"face_aligned":x.face_aligned,"created_at":x.created_at.isoformat()} for x in db.scalars(stmt.order_by(AnimalImage.created_at.desc())).all()]

@app.get("/api/v1/images/{image_id}/file")
def image_file(image_id:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    from fastapi.responses import FileResponse, Response
    
    try: image_uuid=uuid.UUID(image_id)
    except ValueError: raise HTTPException(404,"Image not found")
    image=db.get(AnimalImage,image_uuid)
    if not image: raise HTTPException(404,"Image not found")
    ensure_dog_access(db,user,image.animal_id)
    if user.role=="CLINIC" and image.clinic_id!=clinic_for_user(db,user) and not clinic_has_grant(db,image.animal_id,clinic_for_user(db,user),"images"):
        raise HTTPException(403,"Image access is restricted to the uploading clinic unless explicitly shared")
    if settings.storage_backend.lower()=="local":
        path=(Path(settings.local_storage_path).resolve()/image.storage_key).resolve()
        if Path(settings.local_storage_path).resolve() not in path.parents or not path.is_file(): raise HTTPException(404,"Image file not found")
        return FileResponse(path,media_type=image.content_type,filename=path.name)
    try: content=get_storage().get(image.storage_key)
    except (StorageError,FileNotFoundError) as exc: raise HTTPException(404,"Image file not found") from exc
    return Response(content=content,media_type=image.content_type,headers={"Content-Disposition":f'inline; filename="{Path(image.storage_key).name}"'})

@app.post("/api/v1/identification/search")
async def identify(file:UploadFile=File(...),face_aligned:bool=Form(False),db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    if file.content_type not in ALLOWED_IMAGE_TYPES: raise HTTPException(415,"Upload a JPEG, PNG or WebP image")
    raw=await file.read(settings.max_upload_mb*1024*1024+1)
    if len(raw)>settings.max_upload_mb*1024*1024: raise HTTPException(413,"Image exceeds upload limit")
    valid=(file.content_type=="image/jpeg" and raw.startswith(b"\xff\xd8\xff")) or (file.content_type=="image/png" and raw.startswith(b"\x89PNG\r\n\x1a\n")) or (file.content_type=="image/webp" and raw.startswith(b"RIFF") and raw[8:12]==b"WEBP")
    if not valid: raise HTTPException(400,"Image signature does not match its content type")
    session_id=uuid.uuid4(); key=f"identity_queries/{session_id}{ALLOWED_IMAGE_TYPES[file.content_type]}"
    try: get_storage().put(key,raw)
    except StorageError as exc: raise HTTPException(503,str(exc))
    table=domain_table("identity_verification_sessions")
    payload={"storage_key":key,"content_type":file.content_type,"face_aligned":face_aligned,"status":"QUEUED","candidates":[],"note":"PetFace operates on a five-keypoint face-aligned crop; a whole-dog detector crop is not equivalent."}
    clinic_id=clinic_for_user(db,user) if user.role=="CLINIC" else None
    db.execute(table.insert().values(id=session_id,clinic_id=clinic_id,created_by=user.id,payload=payload,status="QUEUED"))
    job=Job(job_type="IDENTITY_SEARCH",payload={"session_id":str(session_id)},created_by=user.id)
    db.add(job); db.add(AuditLog(actor_id=user.id,action="IDENTITY_SEARCH_SUBMITTED",entity_type="IDENTITY_SESSION",entity_id=session_id)); db.commit()
    return {"session_id":str(session_id),"job_id":str(job.id),"status":"QUEUED","face_aligned":face_aligned,"note":payload["note"]}

@app.get("/api/v1/identification/sessions/{session_id}")
def identification_session(session_id:str,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    try: sid=uuid.UUID(session_id)
    except ValueError: raise HTTPException(404,"Identification session not found")
    t=domain_table("identity_verification_sessions"); row=db.execute(select(t).where(t.c.id==sid)).mappings().first()
    if not row: raise HTTPException(404,"Identification session not found")
    if user.role=="CLINIC" and row["clinic_id"]!=clinic_for_user(db,user): raise HTTPException(403,"Session belongs to another clinic")
    return {"id":str(sid),"status":row["status"],"payload":row["payload"]}

@app.post("/api/v1/identification/sessions/{session_id}/verify")
def verify_identity_candidate(session_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    try: sid=uuid.UUID(session_id); selected=uuid.UUID(data.get("animal_id"))
    except (ValueError,TypeError): raise HTTPException(422,"Valid session and Global Dog ID are required")
    t=domain_table("identity_verification_sessions"); row=db.execute(select(t).where(t.c.id==sid)).mappings().first()
    if not row: raise HTTPException(404,"Identification session not found")
    if user.role=="CLINIC" and row["clinic_id"]!=clinic_for_user(db,user): raise HTTPException(403,"Session belongs to another clinic")
    payload=dict(row["payload"] or {}); candidates=payload.get("candidates",[])
    if selected not in [uuid.UUID(x["animal_id"]) for x in candidates]: raise HTTPException(409,"Selected dog is not a candidate in this session")
    payload.update({"status":"VERIFIED","selected_animal_id":str(selected),"verified_by":str(user.id),"verified_at":datetime.now(timezone.utc).isoformat()})
    db.execute(t.update().where(t.c.id==sid).values(payload=payload,status="VERIFIED"))
    matches=domain_table("identity_matches"); db.execute(matches.insert().values(animal_id=selected,clinic_id=row["clinic_id"],created_by=user.id,payload={"session_id":str(sid),"similarity":next(x["similarity"] for x in candidates if x["animal_id"]==str(selected)),"human_verified":True},status="VERIFIED"))
    db.add(AuditLog(actor_id=user.id,action="IDENTITY_MATCH_VERIFIED",entity_type="ANIMAL",entity_id=selected,details={"session_id":str(sid)})); db.commit()
    return {"session_id":str(sid),"animal_id":str(selected),"identity_verified":True,"medical_record_access":"NOT_GRANTED_BY_IDENTITY_MATCH"}

@app.post("/api/v1/identification/sessions/{session_id}/reject")
def reject_identity_session(session_id:str,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    try: sid=uuid.UUID(session_id)
    except ValueError: raise HTTPException(404,"Identification session not found")
    t=domain_table("identity_verification_sessions"); row=db.execute(select(t).where(t.c.id==sid)).mappings().first()
    if not row: raise HTTPException(404,"Identification session not found")
    if user.role=="CLINIC" and row["clinic_id"]!=clinic_for_user(db,user): raise HTTPException(403,"Session belongs to another clinic")
    payload=dict(row["payload"] or {}); payload.update({"status":"NO_MATCH","rejected_by":str(user.id),"rejected_at":datetime.now(timezone.utc).isoformat()})
    db.execute(t.update().where(t.c.id==sid).values(payload=payload,status="NO_MATCH")); db.add(AuditLog(actor_id=user.id,action="IDENTITY_MATCH_REJECTED",entity_type="IDENTITY_SESSION",entity_id=sid)); db.commit()
    return {"session_id":str(sid),"status":"NO_MATCH"}

@app.post("/api/v1/dogs/{animal_id}/images/{image_id}/verify-embedding")
def verify_gallery_embedding(animal_id:str,image_id:str,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    dog=ensure_dog_access(db,user,animal_id)
    try: iid=uuid.UUID(image_id)
    except ValueError: raise HTTPException(404,"Image not found")
    image=db.get(AnimalImage,iid)
    if not image or image.animal_id!=dog.id: raise HTTPException(404,"Image not found for this dog")
    if user.role=="CLINIC" and image.clinic_id!=clinic_for_user(db,user): raise HTTPException(403,"Image belongs to another clinic")
    embeddings=domain_table("animal_embeddings"); result=db.execute(embeddings.update().where(embeddings.c.animal_image_id==iid).values(verified=True))
    if result.rowcount==0: raise HTTPException(409,"No PetFace embedding exists for this image")
    image.processing_status="GALLERY_VERIFIED"; db.add(AuditLog(actor_id=user.id,action="DOG_EMBEDDING_VERIFIED",entity_type="ANIMAL_IMAGE",entity_id=iid)); db.commit()
    return {"image_id":str(iid),"verified_embeddings":result.rowcount,"status":"GALLERY_VERIFIED"}

@app.post("/api/v1/dogs/{animal_id}/checkins")
def checkin(animal_id:str,data:CheckInIn,db:Session=Depends(get_db),user:User=Depends(require_roles("OWNER"))):
    dog=ensure_dog_access(db,user,animal_id)
    if not owner_consent_granted(db,user.id,"OWNER_DATA_PROCESSING"):
        raise HTTPException(403,"Enable OWNER_DATA_PROCESSING consent in Settings before submitting check-ins")
    log=DailyHealthLog(animal_id=dog.id,owner_id=user.id,**data.model_dump()); db.add(log); db.flush()
    twin=recalculate_twin(db,dog.id); db.add(AuditLog(actor_id=user.id,action="OWNER_CHECKIN_CREATED",entity_type="DAILY_HEALTH_LOG",entity_id=log.id)); db.commit()
    return {"checkin_id":str(log.id),"twin_state_version":twin.version}

@app.get("/api/v1/dogs/{animal_id}/checkins")
def get_checkins(animal_id:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    dog=ensure_dog_access(db,user,animal_id); ensure_clinic_dog_access(db,user,dog,"daily_health_logs")
    return [{"id":str(x.id),"appetite":x.appetite,"activity":x.activity,"water_intake":x.water_intake,"symptoms":x.symptoms,"notes":x.notes,"source":x.source,"observed_at":x.observed_at.isoformat()} for x in db.scalars(select(DailyHealthLog).where(DailyHealthLog.animal_id==dog.id).order_by(DailyHealthLog.observed_at.desc()).limit(100)).all()]

@app.get("/api/v1/dogs/{animal_id}/twin")
def twin(animal_id:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    dog=ensure_dog_access(db,user,animal_id); ensure_clinic_dog_access(db,user,dog,"digital_twin"); row=db.scalar(select(TwinState).where(TwinState.animal_id==dog.id).order_by(TwinState.version.desc()).limit(1))
    return {"version":row.version,"data_completeness":row.data_completeness,"state":row.state} if row else {"version":0,"data_completeness":"INSUFFICIENT","state":{"interpretation":"No twin state has been calculated yet."}}

@app.post("/api/v1/dogs/{animal_id}/twin/recalculate")
def recalculate_twin_endpoint(animal_id:str,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    dog=ensure_dog_access(db,user,animal_id)
    if user.role=="CLINIC" and dog.registration_clinic_id not in (None,clinic_for_user(db,user)) and not clinic_has_grant(db,dog.id,clinic_for_user(db,user),"digital_twin"):
        raise HTTPException(403,"This dog is registered at another clinic. Obtain a Digital Twin sharing grant before recalculating its clinical state.")
    state=recalculate_twin(db,dog.id); db.add(AuditLog(actor_id=user.id,action="TWIN_RECALCULATED",entity_type="ANIMAL",entity_id=dog.id)); db.commit()
    return {"version":state.version,"data_completeness":state.data_completeness,"state":state.state}

@app.post("/api/v1/dogs/{animal_id}/treatment-responses")
def treatment_response(animal_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    dog=ensure_dog_access(db,user,animal_id)
    if user.role=="CLINIC" and dog.registration_clinic_id not in (None,clinic_for_user(db,user)) and not clinic_has_grant(db,dog.id,clinic_for_user(db,user),"digital_twin"):
        raise HTTPException(403,"Treatment-response analysis requires a Digital Twin sharing grant")
    if not str(data.get("metric","")).strip() or not str(data.get("treatment_name","")).strip(): raise HTTPException(422,"Metric and treatment name are required")
    from app.digital_twin.treatment_response import compare_before_after
    try:
        comparison=compare_before_after(data.get("metric",""),data.get("treatment_name",""),data.get("before_value"),data.get("after_value"),data.get("unit"),data.get("unit"))
    except (TypeError,ValueError) as exc: raise HTTPException(422,str(exc))
    payload={**comparison,"before_date":data.get("before_date"),"after_date":data.get("after_date"),"source_observation_ids":data.get("source_observation_ids",[])}
    t=domain_table("treatment_responses"); rid=db.execute(t.insert().values(animal_id=dog.id,clinic_id=clinic_for_user(db,user) if user.role=="CLINIC" else None,created_by=user.id,payload=payload,status="REVIEW_REQUIRED").returning(t.c.id)).scalar_one()
    db.add(AuditLog(actor_id=user.id,action="TREATMENT_RESPONSE_RECORDED",entity_type="TREATMENT_RESPONSE",entity_id=rid)); db.commit()
    return {"id":str(rid),"comparison":payload}

@app.post("/api/v1/dogs/{animal_id}/twin/actuals")
def record_prediction_actual(animal_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    dog=ensure_dog_access(db,user,animal_id)
    if user.role=="CLINIC" and dog.registration_clinic_id not in (None,clinic_for_user(db,user)) and not clinic_has_grant(db,dog.id,clinic_for_user(db,user),"digital_twin"):
        raise HTTPException(403,"Prediction evaluation requires a Digital Twin sharing grant")
    try: prediction_id=uuid.UUID(data.get("prediction_id")); actual=float(data.get("actual_value"))
    except (ValueError,TypeError): raise HTTPException(422,"Valid prediction ID and numeric actual value are required")
    predictions=domain_table("health_predictions"); prediction=db.execute(select(predictions).where(predictions.c.id==prediction_id,predictions.c.animal_id==dog.id)).mappings().first()
    if not prediction: raise HTTPException(404,"Prediction not found for this dog")
    prediction_payload=prediction["payload"] or {}
    if prediction_payload.get("metric")!="weight_kg": raise HTTPException(422,"Actual-value evaluation currently supports only weight_kg projections")
    if data.get("unit")!="kg": raise HTTPException(422,"Weight projection actuals must be recorded in kg")
    expected=prediction_payload.get("projected_value")
    if expected is None: raise HTTPException(409,"This trend record has no numeric projected value to compare")
    comparison={"prediction_id":str(prediction_id),"metric":(prediction["payload"] or {}).get("metric"),"predicted_value":float(expected),"actual_value":actual,"absolute_error":abs(float(expected)-actual),"signed_error":actual-float(expected),"actual_recorded_at":datetime.now(timezone.utc).isoformat(),"unit":data.get("unit"),"prediction_immutable":True}
    history=domain_table("twin_state_history"); rid=db.execute(history.insert().values(animal_id=dog.id,clinic_id=clinic_for_user(db,user) if user.role=="CLINIC" else None,created_by=user.id,payload=comparison,status="PREDICTION_EVALUATED").returning(history.c.id)).scalar_one()
    db.add(AuditLog(actor_id=user.id,action="PREDICTION_ACTUAL_RECORDED",entity_type="TWIN_STATE_HISTORY",entity_id=rid)); db.commit()
    return {"evaluation_id":str(rid),"comparison":comparison}

@app.get("/api/v1/dogs/{animal_id}/medical-history")
def owner_medical_history(animal_id:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    dog=ensure_dog_access(db,user,animal_id)
    if user.role=="CLINIC": ensure_clinic_dog_access(db,user,dog,"medical_history")
    allowed=("appointments","visits","clinical_notes","clinical_observations","vital_measurements","diagnoses","animal_conditions","allergies","surgeries","prescriptions","vaccination_records","lab_results","imaging_reports","imaging_files","treatment_responses")
    result=[]
    for resource in allowed:
        table=domain_table(resource)
        stmt=select(table).where(table.c.animal_id==dog.id)
        if user.role=="CLINIC":
            clinic_id=clinic_for_user(db,user)
            stmt=stmt.where(table.c.clinic_id==clinic_id)
        elif user.role=="OWNER":
            if not owner_consent_granted(db,user.id,"CLINICAL_RECORD_SHARING"):
                raise HTTPException(403,"Clinical record sharing consent is disabled in Owner Settings")
            stmt=stmt.where(table.c.payload["owner_visible"].as_boolean().is_(True))
        for row in db.execute(stmt.order_by(table.c.created_at.desc()).limit(100)).mappings().all():
            result.append({"id":str(row["id"]),"resource":resource,"payload":row["payload"],"status":row["status"],"clinic_id":str(row["clinic_id"]) if row["clinic_id"] else None,"created_at":row["created_at"].isoformat()})
    result.sort(key=lambda x:x["created_at"],reverse=True)
    return {"dog":dog_out(dog),"items":result,"count":len(result),"notice":"Records shown here were explicitly shared with the owner. Owner-reported data remains separate from clinic-authored records."}

@app.get("/api/v1/dogs/{animal_id}/timeline")
def timeline(animal_id:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    dog=ensure_dog_access(db,user,animal_id); ensure_clinic_dog_access(db,user,dog,"daily_health_logs")
    logs=db.scalars(select(DailyHealthLog).where(DailyHealthLog.animal_id==dog.id).order_by(DailyHealthLog.observed_at.desc()).limit(100)).all()
    return [{"id":str(x.id),"type":"OWNER_CHECKIN","timestamp":x.observed_at.isoformat(),"source":x.source,"summary":f"Appetite: {x.appetite or 'not reported'}; activity: {x.activity or 'not reported'}"} for x in logs]

# Typed domain endpoints backed by separate SQL tables; payloads are never shared across clinics.
DOMAIN_ALLOWED={"appointments":{"CLINIC","ADMIN","OWNER"},"visits":{"CLINIC","ADMIN"},"clinical_notes":{"CLINIC","ADMIN"},"clinical_observations":{"CLINIC","ADMIN"},"vital_measurements":{"CLINIC","ADMIN"},"diagnoses":{"CLINIC","ADMIN"},"animal_conditions":{"CLINIC","ADMIN"},"allergies":{"CLINIC","ADMIN"},"surgeries":{"CLINIC","ADMIN"},"medications":{"CLINIC","ADMIN"},"medication_administrations":{"CLINIC","ADMIN"},"prescriptions":{"CLINIC","ADMIN","OWNER"},"vaccines":{"CLINIC","ADMIN"},"vaccination_records":{"CLINIC","ADMIN","OWNER"},"lab_orders":{"CLINIC","ADMIN"},"lab_results":{"CLINIC","ADMIN","OWNER"},"imaging_orders":{"CLINIC","ADMIN"},"imaging_files":{"CLINIC","ADMIN"},"imaging_reports":{"CLINIC","ADMIN","OWNER"},"activity_history":{"CLINIC","ADMIN","OWNER"},"anomaly_events":{"CLINIC","ADMIN","OWNER"},"health_predictions":{"CLINIC","ADMIN","OWNER"},"treatment_responses":{"CLINIC","ADMIN","OWNER"}}

def domain_table(name):
    from app.db import Base
    if name not in Base.metadata.tables: raise HTTPException(404,"Unknown clinical resource")
    return BaseTable(name)

def BaseTable(name):
    from app.db import Base
    return Base.metadata.tables[name]

@app.get("/api/v1/records/{resource}")
def list_records(resource:str,animal_id:str|None=None,db:Session=Depends(get_db),user:User=Depends(current_user)):
    if resource not in DOMAIN_ALLOWED or user.role not in DOMAIN_ALLOWED[resource]: raise HTTPException(403,"Resource access denied")
    t=domain_table(resource); stmt=select(t)
    if animal_id:
        dog=ensure_dog_access(db,user,animal_id); stmt=stmt.where(t.c.animal_id==dog.id)
    if user.role=="OWNER":
        stmt=stmt.where(t.c.animal_id.in_(select(AnimalOwner.animal_id).where(AnimalOwner.owner_id==user.id,AnimalOwner.valid_until.is_(None),AnimalOwner.verification_status.in_(["VERIFIED","DEMO_VERIFIED"]))),t.c.payload["owner_visible"].as_boolean().is_(True))
    elif user.role=="CLINIC":
        from sqlalchemy import and_, exists, or_
        clinic_id=clinic_for_user(db,user); grants=domain_table("record_access_grants")
        shared=exists(select(grants.c.id).where(grants.c.animal_id==t.c.animal_id,grants.c.clinic_id==t.c.clinic_id,grants.c.status=="ACTIVE",grants.c.payload["target_clinic_id"].as_string()==str(clinic_id),grants.c.payload["resources"].contains([resource])))
        stmt=stmt.where(or_(t.c.clinic_id==clinic_id,shared))
    rows=db.execute(stmt.order_by(t.c.created_at.desc()).limit(100)).mappings().all()
    return [{"id":str(r["id"]),"animal_id":str(r["animal_id"]) if r["animal_id"] else None,"clinic_id":str(r["clinic_id"]) if r["clinic_id"] else None,"payload":r["payload"],"status":r["status"],"created_at":r["created_at"].isoformat()} for r in rows]

@app.post("/api/v1/records/{resource}")
def create_record(resource:str,data:dict,db:Session=Depends(get_db),user:User=Depends(current_user)):
    if resource not in DOMAIN_ALLOWED or user.role not in DOMAIN_ALLOWED[resource]: raise HTTPException(403,"Resource access denied")
    if user.role=="OWNER" and resource not in {"appointments","activity_history"}: raise HTTPException(403,"Owner cannot create this record")
    animal_id=data.get("animal_id")
    if not animal_id: raise HTTPException(422,"Select the dog associated with this clinical record")
    dog=ensure_dog_access(db,user,animal_id); animal_id=str(dog.id)
    if user.role=="OWNER" and resource=="appointments":
        # Appointment requests are associated with an owned dog and remain pending clinic confirmation.
        data.setdefault("status","REQUESTED")
        if not data.get("clinic_id"): raise HTTPException(422,"Choose a clinic for the appointment request")
    clinic_id=data.pop("clinic_id",None); payload=data.pop("payload",data)
    if user.role=="CLINIC": clinic_id=clinic_for_user(db,user)
    try: clinic_uuid=uuid.UUID(str(clinic_id)) if clinic_id else None
    except (ValueError,TypeError): raise HTTPException(422,"Invalid clinic ID")
    if clinic_uuid and not db.get(Clinic,clinic_uuid): raise HTTPException(404,"Clinic not found")
    if user.role=="CLINIC": payload.setdefault("owner_visible",False)
    if user.role=="OWNER": payload.setdefault("owner_visible",True)
    payload=validate_record_payload(resource,payload)
    if resource=="vital_measurements": payload=normalize_vital_payload(payload)
    if resource=="prescriptions":
        duration=payload.get("duration_days"); start=payload.get("start_date")
        if duration is not None and start:
            from datetime import date, timedelta
            try: payload["end_date"]=(date.fromisoformat(str(start))+timedelta(days=int(duration)-1)).isoformat()
            except (ValueError,TypeError): raise HTTPException(422,"Prescription start date or duration is invalid")
    if user.role in ("CLINIC","ADMIN") and animal_id and payload.get("owner_visible"):
        linked_owners=db.scalars(select(AnimalOwner.owner_id).where(AnimalOwner.animal_id==uuid.UUID(animal_id),AnimalOwner.valid_until.is_(None))).all()
        if not linked_owners or not all(owner_consent_granted(db,oid,"CLINICAL_RECORD_SHARING") for oid in linked_owners):
            raise HTTPException(403,"The linked owner has not granted CLINICAL_RECORD_SHARING consent")
    if not isinstance(payload,dict): raise HTTPException(422,"Clinical record payload must be a JSON object")
    t=domain_table(resource); row={"animal_id":uuid.UUID(animal_id) if animal_id else None,"clinic_id":clinic_uuid,"created_by":user.id,"payload":payload,"status":data.get("status","ACTIVE")}
    row["status"]=data.get("status",payload.get("status","ACTIVE"))
    result=db.execute(t.insert().values(**row).returning(t.c.id)); rid=result.scalar_one()
    if animal_id and resource in {"vital_measurements","activity_history","diagnoses","prescriptions","vaccination_records","lab_results"}:
        recalculate_twin(db,uuid.UUID(animal_id))
    db.add(AuditLog(actor_id=user.id,action=f"{resource.upper()}_CREATED",entity_type=resource.upper(),entity_id=rid)); db.commit()
    return {"id":str(rid),"resource":resource,"status":row["status"]}

@app.patch("/api/v1/records/{resource}/{record_id}")
def update_record(resource:str,record_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(current_user)):
    if resource not in DOMAIN_ALLOWED or user.role not in DOMAIN_ALLOWED[resource] or user.role=="OWNER": raise HTTPException(403,"Record update is not permitted")
    try: rid=uuid.UUID(record_id)
    except ValueError: raise HTTPException(404,"Record not found")
    t=domain_table(resource); row=db.execute(select(t).where(t.c.id==rid)).mappings().first()
    if not row: raise HTTPException(404,"Record not found")
    if user.role=="CLINIC" and row["clinic_id"]!=clinic_for_user(db,user): raise HTTPException(403,"Record belongs to another clinic")
    if resource=="visits" and row["status"] in {"SIGNED","AMENDED"}: raise HTTPException(409,"Signed clinical records cannot be overwritten. Use the amendment workflow.")
    payload=dict(row["payload"] or {}); payload.update(data.get("payload",data))
    if user.role in ("CLINIC","ADMIN") and payload.get("owner_visible") and row["animal_id"]:
        linked_owners=db.scalars(select(AnimalOwner.owner_id).where(AnimalOwner.animal_id==row["animal_id"],AnimalOwner.valid_until.is_(None))).all()
        if not linked_owners or not all(owner_consent_granted(db,oid,"CLINICAL_RECORD_SHARING") for oid in linked_owners): raise HTTPException(403,"The linked owner has not granted CLINICAL_RECORD_SHARING consent")
    db.execute(t.update().where(t.c.id==rid).values(payload=payload,status=data.get("status",row["status"])))
    db.add(AuditLog(actor_id=user.id,action=f"{resource.upper()}_UPDATED",entity_type=resource.upper(),entity_id=rid,details={"fields":list(data)})); db.commit()
    return {"id":record_id,"status":data.get("status",row["status"]),"payload":payload}

@app.post("/api/v1/records/visits/{record_id}/sign")
def sign_visit(record_id:str,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    try: rid=uuid.UUID(record_id)
    except ValueError: raise HTTPException(404,"Visit not found")
    t=domain_table("visits"); row=db.execute(select(t).where(t.c.id==rid)).mappings().first()
    if not row: raise HTTPException(404,"Visit not found")
    if user.role=="CLINIC" and row["clinic_id"]!=clinic_for_user(db,user): raise HTTPException(403,"Visit belongs to another clinic")
    if row["status"]!="ACTIVE": raise HTTPException(409,"Only an active draft visit can be signed")
    payload=dict(row["payload"] or {}); payload.update({"signed_by":str(user.id),"signed_at":datetime.now(timezone.utc).isoformat()})
    db.execute(t.update().where(t.c.id==rid).values(payload=payload,status="SIGNED"))
    db.add(AuditLog(actor_id=user.id,action="VISIT_SIGNED",entity_type="VISIT",entity_id=rid)); db.commit()
    return {"id":record_id,"status":"SIGNED","signed_at":payload["signed_at"]}

@app.post("/api/v1/records/visits/{record_id}/amend")
def amend_visit(record_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    reason=str(data.get("reason","")).strip()
    if len(reason)<5: raise HTTPException(422,"An amendment reason of at least five characters is required")
    try: rid=uuid.UUID(record_id)
    except ValueError: raise HTTPException(404,"Visit not found")
    t=domain_table("visits"); row=db.execute(select(t).where(t.c.id==rid)).mappings().first()
    if not row or row["status"]!="SIGNED": raise HTTPException(409,"Only a signed visit can be amended")
    if user.role=="CLINIC" and row["clinic_id"]!=clinic_for_user(db,user): raise HTTPException(403,"Visit belongs to another clinic")
    payload={"original_visit_id":str(rid),"amendment_reason":reason,"amended_by":str(user.id),"amended_at":datetime.now(timezone.utc).isoformat(),"changes":data.get("changes",{})}
    new_id=db.execute(t.insert().values(animal_id=row["animal_id"],clinic_id=row["clinic_id"],created_by=user.id,payload=payload,status="AMENDMENT").returning(t.c.id)).scalar_one()
    db.execute(t.update().where(t.c.id==rid).values(status="AMENDED"))
    db.add(AuditLog(actor_id=user.id,action="VISIT_AMENDED",entity_type="VISIT",entity_id=new_id,details={"original_visit_id":str(rid),"reason":reason})); db.commit()
    return {"amendment_id":str(new_id),"original_visit_id":str(rid),"status":"AMENDMENT"}

@app.post("/api/v1/dogs/{animal_id}/ownership-transfer")
def ownership_transfer(animal_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    dog=ensure_dog_access(db,user,animal_id)
    if user.role=="CLINIC" and dog.registration_clinic_id not in (None,clinic_for_user(db,user)) and not clinic_has_grant(db,dog.id,clinic_for_user(db,user),"ownership_management"):
        raise HTTPException(403,"Ownership transfer requires a source-clinic relationship or explicit ownership-management grant")
    try: new_owner_id=uuid.UUID(data.get("new_owner_id"))
    except (ValueError,TypeError): raise HTTPException(400,"New owner ID is invalid")
    new_owner=db.get(User,new_owner_id)
    if not new_owner or new_owner.role!="OWNER": raise HTTPException(400,"New owner must be an owner account")
    now=datetime.now(timezone.utc)
    pending=db.scalar(select(AnimalOwner).where(AnimalOwner.animal_id==dog.id,AnimalOwner.owner_id==new_owner.id,AnimalOwner.valid_until.is_(None),AnimalOwner.verification_status=="PENDING"))
    if pending: raise HTTPException(409,"An ownership verification request is already pending")
    link=AnimalOwner(animal_id=dog.id,owner_id=new_owner.id,relationship_type="OWNER",is_primary=False,verification_status="PENDING",valid_from=now)
    db.add(link); db.add(AuditLog(actor_id=user.id,action="OWNERSHIP_TRANSFER_INITIATED",entity_type="ANIMAL",entity_id=dog.id,details={"new_owner_id":str(new_owner.id),"reason":data.get("reason")})); db.commit()
    return {"relationship_id":str(link.id),"status":"PENDING_VERIFICATION","previous_relationships_preserved":True}

@app.get("/api/v1/dogs/{animal_id}/owners")
def owner_history(animal_id:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    dog=ensure_dog_access(db,user,animal_id)
    if user.role=="OWNER":
        rows=db.scalars(select(AnimalOwner).where(AnimalOwner.animal_id==dog.id,AnimalOwner.owner_id==user.id).order_by(AnimalOwner.valid_from.desc())).all()
    else:
        if user.role=="CLINIC" and dog.registration_clinic_id!=clinic_for_user(db,user) and not clinic_has_grant(db,dog.id,clinic_for_user(db,user),"owners"):
            raise HTTPException(403,"Ownership history is not shared with this clinic")
        rows=db.scalars(select(AnimalOwner).where(AnimalOwner.animal_id==dog.id).order_by(AnimalOwner.valid_from.desc())).all()
    return [{"id":str(x.id),"owner_id":str(x.owner_id),"relationship_type":x.relationship_type,"is_primary":x.is_primary,"verification_status":x.verification_status,"valid_from":x.valid_from.isoformat(),"valid_until":x.valid_until.isoformat() if x.valid_until else None} for x in rows]

@app.get("/api/v1/admin/ownership-requests")
def pending_ownership_requests(db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    rows=db.scalars(select(AnimalOwner).where(AnimalOwner.verification_status=="PENDING",AnimalOwner.valid_until.is_(None)).order_by(AnimalOwner.valid_from.desc())).all()
    result=[]
    for link in rows:
        dog=db.get(Animal,link.animal_id); owner=db.get(User,link.owner_id)
        result.append({"id":str(link.id),"animal_id":str(link.animal_id),"dog_name":dog.name if dog else None,"dog_code":dog.dog_code if dog else None,"owner_id":str(link.owner_id),"owner_name":owner.full_name if owner else None,"owner_email":owner.email if owner else None,"relationship_type":link.relationship_type,"valid_from":link.valid_from.isoformat()})
    return result

@app.post("/api/v1/admin/ownership/{relationship_id}/verify")
def verify_ownership(relationship_id:str,db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    try: rid=uuid.UUID(relationship_id)
    except ValueError: raise HTTPException(404,"Ownership relationship not found")
    link=db.get(AnimalOwner,rid)
    if not link or link.verification_status!="PENDING" or link.valid_until is not None: raise HTTPException(409,"Only a pending ownership relationship can be verified")
    now=datetime.now(timezone.utc)
    previous=db.scalars(select(AnimalOwner).where(AnimalOwner.animal_id==link.animal_id,AnimalOwner.id!=link.id,AnimalOwner.valid_until.is_(None),AnimalOwner.verification_status.in_(["VERIFIED","DEMO_VERIFIED"]))).all()
    for old in previous: old.valid_until=now; old.is_primary=False
    link.verification_status="VERIFIED"; link.is_primary=True
    db.add(AuditLog(actor_id=user.id,action="OWNERSHIP_VERIFIED",entity_type="ANIMAL",entity_id=link.animal_id,details={"relationship_id":str(link.id)})); db.commit()
    return {"relationship_id":str(link.id),"status":"VERIFIED","previous_relationships_closed":len(previous)}

@app.post("/api/v1/admin/ownership/{relationship_id}/reject")
def reject_ownership(relationship_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    try: rid=uuid.UUID(relationship_id)
    except ValueError: raise HTTPException(404,"Ownership relationship not found")
    link=db.get(AnimalOwner,rid)
    if not link or link.verification_status!="PENDING": raise HTTPException(409,"Only a pending ownership relationship can be rejected")
    link.verification_status="REJECTED"; link.valid_until=datetime.now(timezone.utc)
    db.add(AuditLog(actor_id=user.id,action="OWNERSHIP_REJECTED",entity_type="ANIMAL",entity_id=link.animal_id,details={"relationship_id":str(link.id),"reason":data.get("reason")})); db.commit()
    return {"relationship_id":str(link.id),"status":"REJECTED"}

@app.get("/api/v1/owners/consents")
def get_consents(db:Session=Depends(get_db),user:User=Depends(require_roles("OWNER"))):
    from app.models import OwnerConsent
    rows=db.scalars(select(OwnerConsent).where(OwnerConsent.owner_id==user.id).order_by(OwnerConsent.recorded_at.desc())).all()
    latest={}
    for row in rows: latest.setdefault(row.purpose,{"granted":row.granted,"recorded_at":row.recorded_at.isoformat()})
    return latest

@app.post("/api/v1/owners/consents")
def set_consent(data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("OWNER"))):
    from app.models import OwnerConsent
    purpose=data.get("purpose"); granted=data.get("granted")
    if purpose not in {"IMAGE_PROCESSING","CLINICAL_RECORD_SHARING","OWNER_DATA_PROCESSING","DEVICE_INTEGRATION"} or not isinstance(granted,bool): raise HTTPException(422,"A supported consent purpose and boolean granted value are required")
    row=OwnerConsent(owner_id=user.id,purpose=purpose,granted=granted); db.add(row); db.add(AuditLog(actor_id=user.id,action="CONSENT_UPDATED",entity_type="OWNER_CONSENT",entity_id=row.id,details={"purpose":purpose,"granted":granted})); db.commit()
    return {"id":str(row.id),"purpose":purpose,"granted":granted}

@app.post("/api/v1/dogs/{animal_id}/access-grants")
def create_access_grant(animal_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    dog=ensure_dog_access(db,user,animal_id); source_clinic=clinic_for_user(db,user) if user.role=="CLINIC" else dog.registration_clinic_id
    if not source_clinic or (user.role=="CLINIC" and dog.registration_clinic_id not in (None,source_clinic)):
        raise HTTPException(403,"Only the source clinic can share this dog's records")
    try: target_id=uuid.UUID(data.get("target_clinic_id"))
    except (ValueError,TypeError): raise HTTPException(422,"A valid target clinic ID is required")
    if not db.get(Clinic,target_id): raise HTTPException(404,"Target clinic not found")
    resources=data.get("resources",[])
    allowed={"appointments","visits","clinical_notes","clinical_observations","vital_measurements","diagnoses","animal_conditions","allergies","surgeries","medications","prescriptions","vaccination_records","lab_orders","lab_results","imaging_orders","imaging_files","imaging_reports","images","digital_twin","owners","ownership_management","daily_health_logs"}
    if not isinstance(resources,list) or not resources or not set(resources).issubset(allowed): raise HTTPException(422,"Select one or more supported sharing resources")
    t=domain_table("record_access_grants"); payload={"target_clinic_id":str(target_id),"resources":resources,"granted_by":str(user.id),"granted_at":datetime.now(timezone.utc).isoformat()}
    grant_id=db.execute(t.insert().values(animal_id=dog.id,clinic_id=source_clinic,created_by=user.id,payload=payload,status="ACTIVE").returning(t.c.id)).scalar_one()
    db.add(AuditLog(actor_id=user.id,action="CLINICAL_ACCESS_GRANTED",entity_type="ANIMAL",entity_id=dog.id,details={"target_clinic_id":str(target_id),"resources":resources})); db.commit()
    return {"grant_id":str(grant_id),"animal_id":str(dog.id),"target_clinic_id":str(target_id),"resources":resources,"status":"ACTIVE"}

@app.post("/api/v1/dogs/{source_animal_id}/merge-requests")
def request_dog_merge(source_animal_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("CLINIC","ADMIN"))):
    source=ensure_dog_access(db,user,source_animal_id)
    try: target_id=uuid.UUID(data.get("target_animal_id"))
    except (ValueError,TypeError): raise HTTPException(422,"Valid target Global Dog ID is required")
    target=db.get(Animal,target_id)
    if not target or target.id==source.id or target.status!="ACTIVE": raise HTTPException(422,"Target dog must be a different active registry profile")
    if source.microchip_number and target.microchip_number and source.microchip_number!=target.microchip_number: raise HTTPException(409,"Microchip numbers conflict; resolve this before requesting a merge")
    t=domain_table("identity_matches"); payload={"kind":"DOG_MERGE_REQUEST","source_animal_id":str(source.id),"target_animal_id":str(target.id),"reason":str(data.get("reason",""))[:1000],"requested_by":str(user.id),"requested_at":datetime.now(timezone.utc).isoformat()}
    rid=db.execute(t.insert().values(animal_id=source.id,clinic_id=clinic_for_user(db,user) if user.role=="CLINIC" else None,created_by=user.id,payload=payload,status="MERGE_PENDING").returning(t.c.id)).scalar_one()
    db.add(AuditLog(actor_id=user.id,action="DOG_MERGE_REQUESTED",entity_type="ANIMAL",entity_id=source.id,details={"target_animal_id":str(target.id)})); db.commit()
    return {"request_id":str(rid),"status":"MERGE_PENDING"}

@app.get("/api/v1/admin/merge-requests")
def merge_requests(db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    t=domain_table("identity_matches"); rows=db.execute(select(t).where(t.c.status=="MERGE_PENDING").order_by(t.c.created_at.desc())).mappings().all()
    return [{"id":str(x["id"]),"payload":x["payload"],"created_at":x["created_at"].isoformat()} for x in rows]

@app.post("/api/v1/admin/merge-requests/{request_id}/approve")
def approve_merge_request(request_id:str,db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    try: rid=uuid.UUID(request_id)
    except ValueError: raise HTTPException(404,"Merge request not found")
    requests=domain_table("identity_matches"); req=db.execute(select(requests).where(requests.c.id==rid,requests.c.status=="MERGE_PENDING")).mappings().first()
    if not req: raise HTTPException(404,"Pending merge request not found")
    source_id=uuid.UUID(req["payload"]["source_animal_id"]); target_id=uuid.UUID(req["payload"]["target_animal_id"])
    source=db.get(Animal,source_id); target=db.get(Animal,target_id)
    if not source or not target or source.status!="ACTIVE" or target.status!="ACTIVE": raise HTTPException(409,"Source or target dog is no longer active")
    if source.microchip_number and target.microchip_number and source.microchip_number!=target.microchip_number: raise HTTPException(409,"Microchip conflict detected during merge approval")
    if source.microchip_number and not target.microchip_number: target.microchip_number=source.microchip_number
    source.microchip_number=None
    from app.db import Base
    for table_name in ("animal_owners","animal_images","daily_health_logs","animal_embeddings"):
        table=Base.metadata.tables[table_name]; db.execute(table.update().where(table.c.animal_id==source.id).values(animal_id=target.id))
    for table_name in DOMAIN_TABLES:
        table=Base.metadata.tables[table_name]
        if "animal_id" in table.c: db.execute(table.update().where(table.c.animal_id==source.id).values(animal_id=target.id))
    source.status="MERGED"; source.merged_into_id=target.id
    payload=dict(req["payload"]); payload.update({"approved_by":str(user.id),"approved_at":datetime.now(timezone.utc).isoformat(),"canonical_dog_id":str(target.id)})
    db.execute(requests.update().where(requests.c.id==rid).values(payload=payload,status="MERGED"))
    recalculate_twin(db,target.id)
    db.add(AuditLog(actor_id=user.id,action="DOG_PROFILES_MERGED",entity_type="ANIMAL",entity_id=target.id,details={"source_animal_id":str(source.id),"merge_request_id":str(rid)})); db.commit()
    return {"source_animal_id":str(source.id),"canonical_dog_id":str(target.id),"status":"MERGED","history_preserved":True}

@app.post("/api/v1/admin/merge-requests/{request_id}/reject")
def reject_merge_request(request_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    try: rid=uuid.UUID(request_id)
    except ValueError: raise HTTPException(404,"Merge request not found")
    t=domain_table("identity_matches"); row=db.execute(select(t).where(t.c.id==rid,t.c.status=="MERGE_PENDING")).mappings().first()
    if not row: raise HTTPException(404,"Pending merge request not found")
    payload=dict(row["payload"]); payload.update({"rejected_by":str(user.id),"rejected_at":datetime.now(timezone.utc).isoformat(),"rejection_reason":str(data.get("reason",""))[:1000]})
    db.execute(t.update().where(t.c.id==rid).values(payload=payload,status="MERGE_REJECTED")); db.add(AuditLog(actor_id=user.id,action="DOG_MERGE_REJECTED",entity_type="ANIMAL",entity_id=row["animal_id"])); db.commit()
    return {"request_id":str(rid),"status":"MERGE_REJECTED"}

@app.get("/api/v1/admin/clinics")
def clinics(db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    return [{"id":str(x.id),"name":x.name,"city":x.city,"state":x.state,"status":x.status} for x in db.scalars(select(Clinic).order_by(Clinic.name)).all()]
@app.post("/api/v1/admin/clinics")
def create_clinic(data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    c=Clinic(name=data["name"],registration_number=data.get("registration_number"),phone=data.get("phone"),email=data.get("email"),address=data.get("address"),city=data.get("city"),state=data.get("state"),postal_code=data.get("postal_code"))
    db.add(c); db.flush(); db.add(AuditLog(actor_id=user.id,action="CLINIC_CREATED",entity_type="CLINIC",entity_id=c.id)); db.commit(); return {"id":str(c.id),"name":c.name}
@app.post("/api/v1/admin/clinics/{clinic_id}/members")
def add_clinic_member(clinic_id:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    try: clinic_uuid=uuid.UUID(clinic_id); member_uuid=uuid.UUID(data.get("user_id"))
    except (ValueError,TypeError): raise HTTPException(400,"Invalid clinic or user ID")
    clinic=db.get(Clinic,clinic_uuid); member=db.get(User,member_uuid)
    if not clinic or not member or member.role!="CLINIC": raise HTTPException(400,"Valid clinic and clinic-role user are required")
    t=domain_table("clinic_members")
    db.execute(t.insert().values(clinic_id=clinic.id,created_by=member.id,payload={"membership_role":"CLINIC"},status="ACTIVE"))
    db.add(AuditLog(actor_id=user.id,action="CLINIC_MEMBER_ASSIGNED",entity_type="CLINIC",entity_id=clinic.id)); db.commit()
    return {"clinic_id":str(clinic.id),"user_id":str(member.id),"status":"ACTIVE"}

@app.post("/api/v1/admin/users")
def create_user(data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    email=str(data.get("email","")).strip().lower(); role=str(data.get("role","")).upper(); password=str(data.get("password","")); full_name=str(data.get("full_name","")).strip()
    if role not in {"OWNER","CLINIC"} or len(password)<10 or len(full_name)<2 or "@" not in email: raise HTTPException(422,"Provide a valid email, full name, OWNER/CLINIC role and password of at least 10 characters")
    if db.scalar(select(User).where(User.email==email)): raise HTTPException(409,"Email already registered")
    created=User(email=email,password_hash=hash_password(password),role=role,full_name=full_name); db.add(created); db.flush()
    if role=="OWNER": db.add(OwnerProfile(user_id=created.id))
    if role=="CLINIC" and data.get("clinic_id"):
        clinic=db.get(Clinic,uuid.UUID(data["clinic_id"]))
        if not clinic: raise HTTPException(404,"Clinic not found")
        t=domain_table("clinic_members"); db.execute(t.insert().values(clinic_id=clinic.id,created_by=created.id,payload={"membership_role":"CLINIC"},status="ACTIVE"))
    db.add(AuditLog(actor_id=user.id,action="USER_CREATED",entity_type="USER",entity_id=created.id,details={"role":role})); db.commit()
    return {"id":str(created.id),"email":created.email,"role":created.role,"full_name":created.full_name}

@app.post("/api/v1/admin/catalogues/{catalogue}")
def create_catalogue_item(catalogue:str,data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    if catalogue not in {"breeds","coat_colours","medications","vaccines"}: raise HTTPException(404,"Unknown catalogue")
    name=str(data.get("name","")).strip()
    if not name: raise HTTPException(422,"Catalogue item name is required")
    t=domain_table(catalogue); rid=db.execute(t.insert().values(payload=data,status="ACTIVE",created_by=user.id).returning(t.c.id)).scalar_one()
    db.add(AuditLog(actor_id=user.id,action="CATALOGUE_ITEM_CREATED",entity_type=catalogue.upper(),entity_id=rid)); db.commit()
    return {"id":str(rid),"name":name}

@app.get("/api/v1/admin/models")
def model_versions(db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    t=domain_table("model_versions")
    return [{"id":str(x["id"]),"payload":x["payload"],"status":x["status"],"created_at":x["created_at"].isoformat()} for x in db.execute(select(t).order_by(t.c.created_at.desc())).mappings().all()]

@app.get("/api/v1/admin/catalogues")
def catalogues(db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    result={}
    for name in ("breeds","coat_colours","medications","vaccines"):
        t=domain_table(name); result[name]=[{"id":str(x["id"]),"payload":x["payload"],"status":x["status"]} for x in db.execute(select(t).limit(200)).mappings().all()]
    return result

@app.get("/api/v1/admin/users")
def users(db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    return [{"id":str(x.id),"email":x.email,"name":x.full_name,"role":x.role,"active":x.is_active} for x in db.scalars(select(User).order_by(User.created_at.desc()).limit(200)).all()]
@app.post("/api/v1/admin/models")
def register_model_version(data:dict,db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    if not data.get("name") or not data.get("version"): raise HTTPException(422,"Model name and version are required")
    t=domain_table("model_versions"); payload={"name":data["name"],"version":data["version"],"architecture":data.get("architecture"),"checkpoint_sha256":data.get("checkpoint_sha256"),"licence":data.get("licence"),"status":data.get("status","UNVERIFIED"),"notes":data.get("notes")}
    rid=db.execute(t.insert().values(payload=payload,status=payload["status"],created_by=user.id).returning(t.c.id)).scalar_one()
    db.add(AuditLog(actor_id=user.id,action="MODEL_VERSION_REGISTERED",entity_type="MODEL_VERSION",entity_id=rid)); db.commit()
    return {"id":str(rid),"payload":payload}

@app.get("/api/v1/admin/audit-logs")
def audit_logs(db:Session=Depends(get_db),user:User=Depends(require_roles("ADMIN"))):
    return [{"id":str(x.id),"actor_id":str(x.actor_id) if x.actor_id else None,"action":x.action,"entity_type":x.entity_type,"entity_id":str(x.entity_id) if x.entity_id else None,"created_at":x.created_at.isoformat()} for x in db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200)).all()]
@app.get("/api/v1/jobs/{job_id}")
def job_status(job_id:str,db:Session=Depends(get_db),user:User=Depends(current_user)):
    try: job_id=uuid.UUID(job_id)
    except ValueError: raise HTTPException(404,"Job not found")
    j=db.get(Job,job_id)
    if not j: raise HTTPException(404,"Job not found")
    if user.role!="ADMIN" and j.created_by!=user.id: raise HTTPException(403,"Job belongs to another account")
    result={k:j.payload.get(k) for k in ("quality","dog_detection","identity_status","embedding_dimension","note") if j.payload and k in j.payload}
    return {"id":str(j.id),"type":j.job_type,"status":j.status,"attempts":j.attempts,"error":j.error,"result":result}
