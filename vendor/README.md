# External PetFace source (not redistributed)

The official PetFace source is intentionally not copied into this archive. Obtain it from the authors:

```powershell
git clone https://github.com/mapooon/PetFace vendor/PetFace
```

Then obtain the official **dog** pretrained checkpoint through the authors' download instructions and place it at `model/checkpoints/dog.pt`. Do not use a cat checkpoint for dog identification. Review the PetFace non-commercial research-use restriction before downloading or using the dataset, source, or weights.

The adapter mirrors the official `src/backbones/resnet.py` `r50(n_classes=512)` architecture (Torchvision ResNet-50 with a 2048-to-512 Linear + BatchNorm head), loads the official checkpoint's `state_dict_backbone`, and applies the ImageNet mean/std normalization in the official `Reidentification` dataset. It avoids downloading a second ImageNet checkpoint because the official PetFace checkpoint supplies all backbone parameters. It does not silently resize images. Query and enrollment images must already be aligned using the official five-keypoint/AnyFace workflow. The web UI's `face_aligned` checkbox is an explicit operator assertion, not an automatic alignment algorithm. The clinic must verify an enrollment embedding before it enters the searchable gallery.
