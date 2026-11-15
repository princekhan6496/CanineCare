from sqlalchemy import select
from app.db import Base

def register_petface_model(db,checkpoint_sha256):
    table=Base.metadata.tables["model_versions"]
    row=db.execute(select(table.c.id).where(table.c.payload["checkpoint_sha256"].as_string()==checkpoint_sha256).limit(1)).first()
    if row:return row[0]
    payload={"name":"PetFace R50","version":checkpoint_sha256[:12],"architecture":"official PetFace r50 backbone","checkpoint_sha256":checkpoint_sha256,"source_repository":"https://github.com/mapooon/PetFace","licence":"Non-commercial research use only; confirm current upstream terms","calibration_status":"NOT_CALIBRATED"}
    return db.execute(table.insert().values(payload=payload,status="UNVERIFIED").returning(table.c.id)).scalar_one()
