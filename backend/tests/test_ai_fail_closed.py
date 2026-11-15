from app.ai.petface import PetFaceEncoder, PetFaceUnavailable

def test_petface_does_not_fabricate_embeddings():
    encoder = PetFaceEncoder()
    try:
        encoder.load()
    except PetFaceUnavailable as exc:
        assert "MODEL_NOT_CONFIGURED" in str(exc)
    else:
        raise AssertionError("Encoder must fail closed without verified checkpoint")
