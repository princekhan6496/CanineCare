import numpy as np

def cosine_similarity(a,b):
    x=np.asarray(a,dtype=np.float32); y=np.asarray(b,dtype=np.float32)
    if x.ndim!=1 or y.ndim!=1 or x.shape!=y.shape: raise ValueError("Embedding dimensions do not match")
    denom=float(np.linalg.norm(x)*np.linalg.norm(y))
    return float(np.dot(x,y)/denom) if denom else 0.0

def rank_dog_gallery(query_embedding, gallery_rows):
    """Aggregate image-level similarities to dog-level candidates; calibration is external."""
    grouped={}
    for row in gallery_rows:
        score=cosine_similarity(query_embedding,row["embedding"])
        grouped.setdefault(str(row["animal_id"]),[]).append(score)
    ranked=[{"animal_id":animal_id,"similarity":float(np.mean(sorted(scores,reverse=True)[:3])),"reference_images":len(scores)} for animal_id,scores in grouped.items()]
    return sorted(ranked,key=lambda x:x["similarity"],reverse=True)
