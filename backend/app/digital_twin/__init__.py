from datetime import datetime, timezone
from statistics import mean, pstdev
from app.digital_twin.anomaly_detection import detect_isolation_forest

ACTIVITY={"LOW":1.0,"NORMAL":2.0,"HIGH":3.0}
APPETITE={"POOR":1.0,"REDUCED":1.5,"NORMAL":2.0,"INCREASED":2.5,"EXCESSIVE":3.0}

def _ordinal(logs,field,mapping):
    return [(x,mapping[getattr(x,field).upper()]) for x in logs if getattr(x,field) and getattr(x,field).upper() in mapping]

def _linear_projection(points, horizon_days=7):
    # points: ordered (day_index, value); ordinary least squares, no deep-learning claims.
    xs=[float(x) for x,_ in points]; ys=[float(y) for _,y in points]
    xm,ym=mean(xs),mean(ys); denom=sum((x-xm)**2 for x in xs)
    if denom==0:return None
    slope=sum((x-xm)*(y-ym) for x,y in points)/denom
    return {"slope_per_day":round(slope,4),"projected_value":round(ym+slope*((max(xs)+horizon_days)-xm),3),"horizon_days":horizon_days,"method":"ordinary_least_squares","status":"TREND_PROJECTION_NOT_CLINICAL_FORECAST"}

def recalculate_twin(db,animal_id):
    from sqlalchemy import select, func
    from app.db import Base
    from app.models import DailyHealthLog, TwinState
    logs=list(db.scalars(select(DailyHealthLog).where(DailyHealthLog.animal_id==animal_id).order_by(DailyHealthLog.observed_at.asc())))
    latest=logs[-1] if logs else None
    baselines,anomalies,predictions={},[],[]
    for field,mapping in (("activity",ACTIVITY),("appetite",APPETITE)):
        series=_ordinal(logs,field,mapping)
        if len(series)>=5:
            vals=[v for _,v in series]; mu,sd=mean(vals),pstdev(vals)
            baselines[field]={"mean":round(mu,3),"stddev":round(sd,3),"observations":len(vals),"method":"individual_ordinal_mean_v1","status":"ESTABLISHED"}
            if latest and getattr(latest,field) and getattr(latest,field).upper() in mapping:
                val=mapping[getattr(latest,field).upper()]
                if sd>0 and abs(val-mu)>=2*sd:
                    anomalies.append({"metric":field,"observed":getattr(latest,field),"baseline_mean":round(mu,3),"z_score":round((val-mu)/sd,2),"severity":"REVIEW","source_observation_id":str(latest.id),"source":"OWNER_REPORTED","explanation":f"Latest owner-reported {field} differs from this dog's historical pattern. Review in clinical context."})
            if len(vals)>=7:
                predictions.append({"metric":field,"status":"TREND_ONLY","direction":"STABLE" if abs(vals[-1]-vals[0])<0.5 else ("INCREASING" if vals[-1]>vals[0] else "DECREASING"),"observations":len(vals),"clinical_prediction":False})
            for outlier_index in detect_isolation_forest(vals):
                observation=series[outlier_index][0]
                if not any(a.get("source_observation_id")==str(observation.id) and a.get("metric")==field for a in anomalies):
                    anomalies.append({"metric":field,"observed":getattr(observation,field),"severity":"REVIEW","source_observation_id":str(observation.id),"source":"OWNER_REPORTED","algorithm":"IsolationForest","explanation":f"Isolation Forest flagged this {field} observation as unusual relative to this dog's own history."})
        else: baselines[field]={"status":"INSUFFICIENT_DATA","observations":len(series),"minimum_required":5}

    # Vitals/weight are sourced from clinic-authored vital_measurements records only.
    vital_table=Base.metadata.tables["vital_measurements"]
    vital_rows=db.execute(select(vital_table.c.id,vital_table.c.payload,vital_table.c.created_at).where(vital_table.c.animal_id==animal_id).order_by(vital_table.c.created_at.asc())).all()
    vital_series={}
    for row in vital_rows:
        payload=row.payload or {}; metric=str(payload.get("metric",payload.get("measurement_type",""))).lower()
        try: value=float(payload.get("value"))
        except (TypeError,ValueError): continue
        if metric in {"weight","weight_kg","activity_score","heart_rate","temperature","temperature_c","respiratory_rate","systolic_bp","diastolic_bp","body_condition_score","pain_score"}:
            vital_series.setdefault(metric,[]).append((row.created_at,value,str(row.id)))
    clinical_metrics={}
    for metric,series in vital_series.items():
        values=[v for _,v,_ in series]
        metric_state={"observations":len(values),"latest_value":values[-1],"latest_at":series[-1][0].isoformat(),"source":"CLINIC_RECORDED"}
        if len(values)>=5:
            mu,sd=mean(values),pstdev(values)
            metric_state["baseline"]={"mean":round(mu,3),"stddev":round(sd,3),"observations":len(values),"method":"individual_mean_stddev_v1","status":"ESTABLISHED"}
            if sd>0 and abs(values[-1]-mu)>=2*sd:
                anomalies.append({"metric":metric,"observed":values[-1],"baseline_mean":round(mu,3),"z_score":round((values[-1]-mu)/sd,2),"severity":"REVIEW","source_observation_id":series[-1][2],"source":"CLINIC_RECORDED","explanation":f"Latest {metric} is more than two historical standard deviations from the individual baseline. Veterinary review is required."})
        else: metric_state["baseline"]={"status":"INSUFFICIENT_DATA","minimum_required":5}
        if metric in {"weight","weight_kg","activity_score"} and len(values)>=5:
            start=series[0][0]; points=[((stamp-start).total_seconds()/86400,val) for stamp,val,_ in series]
            projection=_linear_projection(points)
            if projection: predictions.append({"metric":metric,**projection,"source_observation_ids":[x[2] for x in series]})
        clinical_metrics[metric]=metric_state
    latest_payload=None
    if latest:
        latest_payload={"id":str(latest.id),"appetite":latest.appetite,"activity":latest.activity,"water_intake":latest.water_intake,"symptoms":latest.symptoms,"behaviour_changes":latest.behaviour_changes,"observed_at":latest.observed_at.isoformat(),"source":latest.source}
    previous=db.scalar(select(func.max(TwinState.version)).where(TwinState.animal_id==animal_id)) or 0
    state={"calculated_at":datetime.now(timezone.utc).isoformat(),"latest_owner_observation":latest_payload,
      "observation_counts":{"owner_checkins":len(logs),"clinic_vital_measurements":len(vital_rows)},"clinical_measurements":clinical_metrics,
      "individual_baselines":baselines,"anomalies":anomalies,"predictions":predictions,
      "data_completeness":"PARTIAL" if logs or vital_rows else "INSUFFICIENT",
      "interpretation":"Owner-reported trends and statistical deviations support monitoring only and are not diagnoses. Linear projections are descriptive, not clinical forecasts. A veterinarian must interpret clinical significance.",
      "source_observation_ids":[str(x.id) for x in logs]+[str(x.id) for x in vital_rows]}
    version=previous+1
    state["version"]=version
    anomaly_table=Base.metadata.tables["anomaly_events"]
    prediction_table=Base.metadata.tables["health_predictions"]
    baseline_table=Base.metadata.tables["health_baselines"]
    anomaly_ids=[]; prediction_ids=[]; baseline_ids=[]
    for metric, baseline in baselines.items():
        baseline_payload={"metric":metric,**baseline,"twin_version":version,
                          "source_observation_ids":[str(x.id) for x in logs if getattr(x,metric,None) is not None]}
        bid=db.execute(baseline_table.insert().values(animal_id=animal_id,payload=baseline_payload,status=baseline.get("status","UNKNOWN")).returning(baseline_table.c.id)).scalar_one()
        baseline_ids.append(str(bid))
    for metric, metric_state in clinical_metrics.items():
        baseline=metric_state.get("baseline",{"status":"INSUFFICIENT_DATA"})
        baseline_payload={"metric":metric,**baseline,"twin_version":version,"source":"CLINIC_RECORDED"}
        bid=db.execute(baseline_table.insert().values(animal_id=animal_id,payload=baseline_payload,status=baseline.get("status","UNKNOWN")).returning(baseline_table.c.id)).scalar_one()
        baseline_ids.append(str(bid))
    for anomaly in anomalies:
        aid=db.execute(anomaly_table.insert().values(animal_id=animal_id,payload={**anomaly,"twin_version":version},status="OPEN").returning(anomaly_table.c.id)).scalar_one()
        anomaly_ids.append(str(aid))
    for prediction in predictions:
        pid=db.execute(prediction_table.insert().values(animal_id=animal_id,payload={**prediction,"twin_version":version},status="TREND_ONLY").returning(prediction_table.c.id)).scalar_one()
        prediction_ids.append(str(pid))
    state["baseline_record_ids"]=baseline_ids
    state["anomaly_record_ids"]=anomaly_ids; state["prediction_record_ids"]=prediction_ids
    state["model_versions"]={"twin_engine":"caninecare-twin-v1","baseline":"individual-mean-stddev-v1","anomaly":"statistical-zscore+isolation-forest-v1","forecast":"ordinary-least-squares-v1"}
    row=TwinState(animal_id=animal_id,version=version,state=state,data_completeness=state["data_completeness"])
    db.add(row); db.flush()
    return row
