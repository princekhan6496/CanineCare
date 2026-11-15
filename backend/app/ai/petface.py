"""Official PetFace ResNet-50 embedding adapter.

Checkpoint format is read from the official PetFace re-identification script:
`state_dict_backbone` loaded into `backbones.resnet.r50()`; that model is a
Torchvision ResNet-50 with a 2048->512 Linear + BatchNorm1d head.
"""
from pathlib import Path
import hashlib


class PetFaceUnavailable(RuntimeError):
    pass


class PetFaceEncoder:
    def __init__(self, checkpoint_path=None, repo_path=None, device="cpu"):
        from app.core.config import settings
        self.checkpoint_path = Path(checkpoint_path or settings.petface_checkpoint).resolve()
        self.repo_path = Path(repo_path or settings.petface_repo_path).resolve()
        self.device_name = device or settings.petface_device
        self.loaded = False
        self.model = None
        self.device = None
        self.transform = None
        self.embedding_dimension = None
        self.checkpoint_sha256 = None

    def load(self):
        if not self.checkpoint_path.is_file():
            raise PetFaceUnavailable(
                f"MODEL_NOT_CONFIGURED: official PetFace checkpoint not found at {self.checkpoint_path}"
            )
        try:
            import torch
            import torch.nn as nn
            import torch.nn.functional as F
            from torchvision.models import resnet50
            from torchvision import transforms

            # Mirrors official src/backbones/resnet.py r50(n_classes=512), but
            # avoids downloading ImageNet weights: the supplied PetFace checkpoint
            # replaces every backbone parameter immediately below.
            backbone = resnet50(weights=None)
            backbone.fc = nn.Sequential(
                nn.Linear(backbone.fc.in_features, 512),
                nn.BatchNorm1d(512),
            )
            state = torch.load(self.checkpoint_path, map_location="cpu", weights_only=True)
            if not isinstance(state, dict) or not isinstance(state.get("state_dict_backbone"), dict):
                raise PetFaceUnavailable(
                    "Checkpoint must be an official PetFace training checkpoint containing state_dict_backbone"
                )
            backbone.load_state_dict(state["state_dict_backbone"], strict=True)
            self.device = torch.device(self.device_name)
            self.model = backbone.to(self.device).eval()
            self.transform = transforms.Compose([
                transforms.ToTensor(),
                transforms.Normalize(mean=(0.485, 0.456, 0.406), std=(0.229, 0.224, 0.225)),
            ])
            self._normalize = F.normalize
            digest = hashlib.sha256()
            with self.checkpoint_path.open("rb") as checkpoint_file:
                for chunk in iter(lambda: checkpoint_file.read(1024 * 1024), b""):
                    digest.update(chunk)
            self.checkpoint_sha256 = digest.hexdigest()
            self.embedding_dimension = 512
            self.loaded = True
        except PetFaceUnavailable:
            raise
        except Exception as exc:
            raise PetFaceUnavailable(f"Official PetFace ResNet-50 checkpoint could not be loaded: {exc}") from exc

    def encode(self, image, *, face_aligned=False):
        if not face_aligned:
            raise PetFaceUnavailable(
                "ALIGNMENT_REQUIRED: provide a dog-face crop aligned with AnyFace's five keypoints and the official dog template."
            )
        if not self.loaded:
            self.load()
        from PIL import Image
        import torch
        if isinstance(image, (str, Path)):
            image = Image.open(image)
        if not isinstance(image, Image.Image):
            raise TypeError("encode expects a PIL image or image path")
        tensor = self.transform(image.convert("RGB")).unsqueeze(0).to(self.device)
        with torch.inference_mode():
            output = self.model(tensor)
        if output.ndim != 2 or output.shape[0] != 1 or output.shape[1] != 512:
            raise PetFaceUnavailable(f"Unexpected official PetFace output shape: {tuple(output.shape)}")
        embedding = self._normalize(output, dim=1)[0].detach().cpu().float().tolist()
        return embedding
