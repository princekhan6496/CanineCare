"""Pure validation rules for clinical record payloads."""
from fastapi import HTTPException

def normalize_vital_payload(payload):
    metric=str(payload.get("metric","")).lower(); unit=str(payload.get("unit","")).lower()
    try: value=float(payload.get("value"))
    except (TypeError,ValueError): raise HTTPException(422,"Vital measurement requires a numeric value; missing is not zero")
    import math
    if not math.isfinite(value): raise HTTPException(422,"Vital measurement must be finite")
    if metric in {"weight","weight_kg"}:
        if unit in {"lb","lbs"}: value*=0.45359237
        elif unit not in {"kg","kilogram","kilograms"}: raise HTTPException(422,"Weight unit must be kg or lb")
        if not 0.1<=value<=200: raise HTTPException(422,"Weight is outside the accepted data-quality bounds (0.1–200 kg)")
        metric="weight_kg"; unit="kg"
    elif metric in {"temperature","temperature_c"}:
        if unit in {"f","°f","fahrenheit"}: value=(value-32)*5/9
        elif unit not in {"c","°c","celsius"}: raise HTTPException(422,"Temperature unit must be C or F")
        if not 25<=value<=45: raise HTTPException(422,"Temperature is outside the accepted data-quality bounds (25–45 °C)")
        metric="temperature_c"; unit="C"
    elif metric in {"heart_rate","heart_rate_bpm"}:
        if unit not in {"bpm","beats/min",""}: raise HTTPException(422,"Heart rate unit must be bpm")
        if not 20<=value<=300: raise HTTPException(422,"Heart rate is outside the accepted data-quality bounds (20–300 bpm)")
        metric="heart_rate"; unit="bpm"
    elif metric in {"respiratory_rate","respiratory_rate_per_min"}:
        if unit not in {"breaths/min","rpm",""}: raise HTTPException(422,"Respiratory rate unit must be breaths/min")
        if not 1<=value<=120: raise HTTPException(422,"Respiratory rate is outside the accepted data-quality bounds (1–120 breaths/min)")
        metric="respiratory_rate"; unit="breaths/min"
    elif metric in {"systolic_bp","diastolic_bp"}:
        if unit not in {"mmhg",""}: raise HTTPException(422,"Blood pressure unit must be mmHg")
        if metric=="systolic_bp" and not 30<=value<=300: raise HTTPException(422,"Systolic pressure is outside the accepted data-quality bounds")
        if metric=="diastolic_bp" and not 10<=value<=200: raise HTTPException(422,"Diastolic pressure is outside the accepted data-quality bounds")
        unit="mmHg"
    elif metric=="body_condition_score" and not 1<=value<=9: raise HTTPException(422,"Body condition score must be between 1 and 9")
    elif metric=="pain_score" and not 0<=value<=10: raise HTTPException(422,"Pain score must be between 0 and 10")
    else: raise HTTPException(422,"Unsupported vital measurement type")
    payload.update({"metric":metric,"value":round(value,4),"unit":unit,"source":"CLINIC_RECORDED"})
    return payload

def validate_record_payload(resource,payload):
    required={"appointments":["appointment_date","reason"],"visits":["visit_type","chief_complaint"],"clinical_notes":["content"],"clinical_observations":["observation"],"vital_measurements":["metric","value","unit"],"diagnoses":["name"],"animal_conditions":["condition"],"allergies":["allergen"],"surgeries":["procedure"],"medications":["name"],"prescriptions":["medication","dose","route","frequency"],"medication_administrations":["medication","administered_at"],"vaccination_records":["vaccine","administered_at"],"lab_orders":["test_name"],"lab_results":["test_name","parameter","value","unit"],"imaging_orders":["modality","body_region"],"imaging_reports":["report"],"anomaly_events":["metric","severity"]}
    missing=[key for key in required.get(resource,[]) if payload.get(key) in (None,"")]
    if missing: raise HTTPException(422,detail={"message":"Required clinical fields are missing","fields":missing})
    if resource=="appointments":
        from datetime import date
        try: date.fromisoformat(str(payload["appointment_date"]))
        except ValueError: raise HTTPException(422,"Appointment date must be ISO YYYY-MM-DD")
    if resource=="prescriptions":
        try:
            if float(payload["dose"])<=0: raise ValueError()
            if int(payload.get("duration_days",1))<1: raise ValueError()
        except (ValueError,TypeError): raise HTTPException(422,"Prescription dose and duration must be positive")
    return payload

