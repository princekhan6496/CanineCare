# Model checkpoint setup

CanineCare intentionally does not ship pretrained model weights. Obtain the official PetFace dog checkpoint from the authors through the official repository instructions, and place the permitted checkpoint at `model/checkpoints/dog.pt` (or set `PETFACE_CHECKPOINT`). The official repository is https://github.com/mapooon/PetFace.

**Important licence restriction:** the official PetFace README states that its dataset, code and pretrained models are for non-commercial research purposes only. Do not use these assets in a commercial deployment without written permission or a separately licensed alternative. Review the current licence/terms directly before downloading or redistributing anything. The CanineCare ZIP does not contain PetFace data or weights.

The official workflow uses AnyFace to detect five facial keypoints and `src/face_align.py` with the provided source keypoints to align a dog face. A whole-dog detector crop is not equivalent to a PetFace-aligned face. CanineCare therefore fails closed when a query is not marked as correctly aligned or the official checkpoint/source is unavailable. It never generates placeholder vectors or synthetic match scores.
