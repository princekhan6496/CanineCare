import pytest
from app.ai.retrieval import cosine_similarity, rank_dog_gallery
from app.ai.petface import PetFaceEncoder, PetFaceUnavailable

def test_cosine_similarity_identical_vectors():
    assert cosine_similarity([1, 0, 0], [1, 0, 0]) == pytest.approx(1.0)

def test_cosine_similarity_orthogonal_vectors():
    assert cosine_similarity([1, 0], [0, 1]) == pytest.approx(0.0)

def test_cosine_similarity_rejects_dimension_mismatch():
    with pytest.raises(ValueError): cosine_similarity([1, 0], [1, 0, 1])

def test_gallery_aggregates_multiple_images_by_dog():
    rows=[{"animal_id":"dog-a","embedding":[1,0]}, {"animal_id":"dog-a","embedding":[.9,.1]}, {"animal_id":"dog-b","embedding":[0,1]}]
    ranked=rank_dog_gallery([1,0],rows)
    assert ranked[0]["animal_id"]=="dog-a"
    assert ranked[0]["reference_images"]==2

def test_petface_fails_closed_without_verified_checkpoint():
    encoder=PetFaceEncoder()
    with pytest.raises(PetFaceUnavailable): encoder.load()

def test_identity_verification_requires_calibrated_thresholds():
    from app.ai.verification import decide_identity
    result=decide_identity([{"animal_id":"a","similarity":0.99}],None,None)
    assert result["status"]=="HUMAN_REVIEW_REQUIRED"

def test_identity_verification_rejects_ambiguous_margin():
    from app.ai.verification import decide_identity
    result=decide_identity([{"animal_id":"a","similarity":0.91},{"animal_id":"b","similarity":0.90}],0.8,0.05)
    assert result["status"]=="HUMAN_REVIEW_REQUIRED"

def test_petface_requires_face_alignment_before_inference():
    encoder=PetFaceEncoder()
    with pytest.raises(PetFaceUnavailable, match="ALIGNMENT_REQUIRED"):
        encoder.encode("does-not-need-to-exist.jpg", face_aligned=False)

def test_isolation_forest_skips_short_history():
    from app.digital_twin.anomaly_detection import detect_isolation_forest
    assert detect_isolation_forest([1, 2, 1, 2, 1]) == []

def test_treatment_response_is_descriptive_not_causal():
    from app.digital_twin.treatment_response import compare_before_after
    result=compare_before_after("weight_kg","diet plan",10,9.5,"kg","kg")
    assert result["absolute_change"] == -0.5
    assert "does not establish treatment causation" in result["interpretation"]
