from datetime import date, timedelta
from sqlalchemy import select
from app.db import SessionLocal
from app.models import User, Clinic, Animal, AnimalOwner, OwnerProfile, OwnerConsent, AuditLog, DOMAIN_TABLES
from app.db import Base
from app.security import hash_password
from app.digital_twin import recalculate_twin

def main():
 db=SessionLocal()
 try:
  accounts=[("owner@demo.local","OwnerDemo@123","OWNER","Demo Owner"),("clinic@demo.local","ClinicDemo@123","CLINIC","Demo Clinic User"),("admin@demo.local","AdminDemo@123","ADMIN","Platform Admin")]
  users={}
  for email,pw,role,name in accounts:
   u=db.scalar(select(User).where(User.email==email))
   if not u: u=User(email=email,password_hash=hash_password(pw),role=role,full_name=name); db.add(u); db.flush()
   users[role]=u
  if not db.scalar(select(OwnerProfile).where(OwnerProfile.user_id==users["OWNER"].id)):
   db.add(OwnerProfile(user_id=users["OWNER"].id,phone="9000000001",city="Nagpur",state="Maharashtra",verification_status="DEMO_VERIFIED"))
  for purpose,granted in [("OWNER_DATA_PROCESSING",True),("IMAGE_PROCESSING",True),("CLINICAL_RECORD_SHARING",True),("DEVICE_INTEGRATION",False)]:
   if not db.scalar(select(OwnerConsent).where(OwnerConsent.owner_id==users["OWNER"].id,OwnerConsent.purpose==purpose)):
    db.add(OwnerConsent(owner_id=users["OWNER"].id,purpose=purpose,granted=granted))
  clinic=db.scalar(select(Clinic).where(Clinic.name=="CanineCare Demo Clinic"))
  if not clinic: clinic=Clinic(name="CanineCare Demo Clinic",city="Nagpur",state="Maharashtra",status="ACTIVE"); db.add(clinic); db.flush()
  members=Base.metadata.tables["clinic_members"]
  existing=db.execute(select(members.c.id).where(members.c.created_by==users["CLINIC"].id,members.c.clinic_id==clinic.id)).first()
  if not existing: db.execute(members.insert().values(clinic_id=clinic.id,created_by=users["CLINIC"].id,payload={"membership_role":"CLINIC"},status="ACTIVE"))
  dogs=[("CC-DEMO00001","Bruno","Mixed","MALE","Brown and white"),("CC-DEMO00002","Milo","Labrador Retriever","MALE","Golden")]
  for code,name,breed,sex,coat in dogs:
   d=db.scalar(select(Animal).where(Animal.dog_code==code))
   if not d:
    d=Animal(dog_code=code,name=name,sex=sex,breed=breed,coat_colour=coat,registration_clinic_id=clinic.id,created_by=users["CLINIC"].id,is_demo=True); db.add(d); db.flush()
    db.add(AnimalOwner(animal_id=d.id,owner_id=users["OWNER"].id,verification_status="DEMO_VERIFIED"))
  # Idempotent, clearly-labelled clinical examples for the first demo dog.
  bruno=db.scalar(select(Animal).where(Animal.dog_code=="CC-DEMO00001"))
  if bruno:
   appointments=Base.metadata.tables["appointments"]
   visits=Base.metadata.tables["visits"]
   vitals=Base.metadata.tables["vital_measurements"]
   diagnoses=Base.metadata.tables["diagnoses"]
   prescriptions=Base.metadata.tables["prescriptions"]
   vaccines=Base.metadata.tables["vaccination_records"]
   labs=Base.metadata.tables["lab_results"]
   demo_key={"animal_id":bruno.id,"status":"DEMO"}
   if not db.execute(select(appointments.c.id).where(appointments.c.animal_id==bruno.id,appointments.c.payload["demo_key"].as_string()=="bruno-checkup")).first():
    db.execute(appointments.insert().values(**demo_key,clinic_id=clinic.id,created_by=users["CLINIC"].id,payload={"demo_key":"bruno-checkup","appointment_date":(date.today()+timedelta(days=7)).isoformat(),"appointment_type":"Routine check-up","reason":"Routine wellness review","status":"SCHEDULED","owner_visible":True}))
   if not db.execute(select(visits.c.id).where(visits.c.animal_id==bruno.id,visits.c.payload["demo_key"].as_string()=="bruno-baseline-visit")).first():
    db.execute(visits.insert().values(**demo_key,clinic_id=clinic.id,created_by=users["CLINIC"].id,payload={"demo_key":"bruno-baseline-visit","visit_type":"Wellness examination","chief_complaint":"Routine wellness check","assessment":"Demo baseline examination; not a real clinical assessment.","follow_up_date":(date.today()+timedelta(days=30)).isoformat(),"owner_visible":True}))
   if not db.execute(select(vitals.c.id).where(vitals.c.animal_id==bruno.id, vitals.c.payload["demo_key"].as_string()=="bruno-weight-1")).first():
    for i,kg in enumerate((18.2,18.4,18.3),1):
     db.execute(vitals.insert().values(**demo_key,clinic_id=clinic.id,created_by=users["CLINIC"].id,payload={"demo_key":f"bruno-weight-{i}","metric":"weight_kg","value":kg,"unit":"kg","source":"CLINIC_RECORDED","owner_visible":True}))
   if not db.execute(select(diagnoses.c.id).where(diagnoses.c.animal_id==bruno.id,diagnoses.c.payload["demo_key"].as_string()=="bruno-demo-diagnosis")).first():
    db.execute(diagnoses.insert().values(**demo_key,clinic_id=clinic.id,created_by=users["CLINIC"].id,payload={"demo_key":"bruno-demo-diagnosis","name":"Routine wellness examination","certainty":"OBSERVATION","notes":"Demo record only; no disease diagnosis is asserted.","owner_visible":True}))
   if not db.execute(select(prescriptions.c.id).where(prescriptions.c.animal_id==bruno.id,prescriptions.c.payload["demo_key"].as_string()=="bruno-demo-prescription")).first():
    db.execute(prescriptions.insert().values(**demo_key,clinic_id=clinic.id,created_by=users["CLINIC"].id,payload={"demo_key":"bruno-demo-prescription","medication":"Demo medication record (not a treatment instruction)","dose":"1","dose_unit":"tablet","route":"ORAL","frequency":"As recorded by clinician","duration_days":1,"status":"DEMO_ONLY","owner_visible":True}))
   if not db.execute(select(vaccines.c.id).where(vaccines.c.animal_id==bruno.id,vaccines.c.payload["demo_key"].as_string()=="bruno-demo-vaccine")).first():
    db.execute(vaccines.insert().values(**demo_key,clinic_id=clinic.id,created_by=users["CLINIC"].id,payload={"demo_key":"bruno-demo-vaccine","vaccine":"Demo vaccination record","administered_at":date.today().isoformat(),"batch":"DEMO-NOT-REAL","owner_visible":True}))
   if not db.execute(select(labs.c.id).where(labs.c.animal_id==bruno.id,labs.c.payload["demo_key"].as_string()=="bruno-demo-lab")).first():
    db.execute(labs.insert().values(**demo_key,clinic_id=clinic.id,created_by=users["CLINIC"].id,payload={"demo_key":"bruno-demo-lab","test_name":"Demo CBC","parameter":"Demo parameter","value":"Not a measured result","unit":"N/A","verification_status":"DEMO_ONLY","owner_visible":True}))
   from app.models import DailyHealthLog
   if not db.scalar(select(DailyHealthLog).where(DailyHealthLog.animal_id==bruno.id)):
    for appetite,activity in (("NORMAL","NORMAL"),("NORMAL","HIGH"),("NORMAL","NORMAL")):
     db.add(DailyHealthLog(animal_id=bruno.id,owner_id=users["OWNER"].id,appetite=appetite,activity=activity,water_intake="NORMAL",symptoms=[],behaviour_changes=[],notes="Seeded demo observation; not a real patient report.",source="DEMO_OWNER_REPORTED"))
   db.flush(); recalculate_twin(db,bruno.id)
  db.commit(); print("Seed complete. Three demo accounts, two demo dogs and demo clinical history are ready.")
  print("Owner: owner@demo.local / OwnerDemo@123")
  print("Clinic: clinic@demo.local / ClinicDemo@123")
  print("Admin: admin@demo.local / AdminDemo@123")
 finally: db.close()
if __name__=="__main__": main()
