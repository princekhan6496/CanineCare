def detect_isolation_forest(values, contamination=0.1):
    """Return indices of outliers only when there is sufficient individual history."""
    if len(values)<10: return []
    try:
        from sklearn.ensemble import IsolationForest
        import numpy as np
        model=IsolationForest(n_estimators=100,contamination=contamination,random_state=42)
        labels=model.fit_predict(np.asarray(values,dtype=float).reshape(-1,1))
        return [i for i,label in enumerate(labels) if label==-1]
    except Exception:
        return []
