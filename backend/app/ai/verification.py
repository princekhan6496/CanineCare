def decide_identity(candidates,threshold,minimum_margin):
    """Return a suggestion only when externally calibrated thresholds are explicitly supplied."""
    if threshold is None or minimum_margin is None:
        return {"status":"HUMAN_REVIEW_REQUIRED","selected":None,"reason":"No calibrated open-set threshold is configured."}
    ranked=sorted(candidates,key=lambda x:x["similarity"],reverse=True)
    if not ranked: return {"status":"UNKNOWN_DOG","selected":None,"reason":"No verified gallery candidates exist."}
    second=ranked[1]["similarity"] if len(ranked)>1 else 0.0
    margin=ranked[0]["similarity"]-second
    if ranked[0]["similarity"]<threshold or margin<minimum_margin:
        return {"status":"HUMAN_REVIEW_REQUIRED","selected":None,"top_candidate":ranked[0],"margin":round(margin,6)}
    return {"status":"SUGGESTED_MATCH","selected":ranked[0],"margin":round(margin,6),"human_confirmation_required":True}
