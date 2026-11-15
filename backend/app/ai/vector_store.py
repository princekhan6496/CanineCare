"""pgvector-backed verified image gallery. Embeddings are accepted only from a loaded model adapter."""
import math
from sqlalchemy import select
from app.db import Base

def insert_embedding(db,animal_id,image_id,model_version_id,embedding,verified=False):
    vector=[float(x) for x in embedding]
    if not vector or not all(math.isfinite(x) for x in vector): raise ValueError("Embedding must be a non-empty finite vector")
    table=Base.metadata.tables["animal_embeddings"]
    result=db.execute(table.insert().values(animal_id=animal_id,animal_image_id=image_id,model_version_id=model_version_id,embedding=vector,embedding_dimension=len(vector),verified=verified).returning(table.c.id))
    return result.scalar_one()

def search_verified_gallery(db,query_embedding,model_version_id,limit=100):
    vector=[float(x) for x in query_embedding]
    if not vector or not all(math.isfinite(x) for x in vector): raise ValueError("Query embedding must be a non-empty finite vector")
    table=Base.metadata.tables["animal_embeddings"]
    distance=table.c.embedding.cosine_distance(vector)
    rows=db.execute(select(table.c.animal_id,table.c.animal_image_id,distance.label("distance"))
        .where(table.c.verified.is_(True),table.c.embedding_dimension==len(vector),table.c.model_version_id==model_version_id)
        .order_by(distance).limit(limit)).all()
    return [{"animal_id":row.animal_id,"image_id":row.animal_image_id,"similarity":round(1-float(row.distance),6)} for row in rows]
