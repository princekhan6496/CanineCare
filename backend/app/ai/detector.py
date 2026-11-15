"""Real COCO-pretrained Faster R-CNN dog detector; downloads official weights on first use."""
from pathlib import Path

class DetectorUnavailable(RuntimeError): pass

class FasterRCNNDogDetector:
    DOG_COCO_LABEL = 18
    def __init__(self, device: str | None = None, threshold: float = 0.65):
        self.device_name=device; self.threshold=threshold; self.model=None; self.device=None; self.transforms=None
    def load(self):
        try:
            import torch
            from torchvision.models.detection import fasterrcnn_resnet50_fpn, FasterRCNN_ResNet50_FPN_Weights
            weights=FasterRCNN_ResNet50_FPN_Weights.DEFAULT
            self.transforms=weights.transforms()
            self.model=fasterrcnn_resnet50_fpn(weights=weights)
            self.device=torch.device(self.device_name or ("cuda" if torch.cuda.is_available() else "cpu"))
            self.model.to(self.device).eval()
        except Exception as exc: raise DetectorUnavailable(f"Faster R-CNN weights/runtime unavailable: {exc}") from exc
    def detect(self, image_path: str | Path):
        if self.model is None: self.load()
        import torch
        from PIL import Image
        image=Image.open(image_path).convert("RGB")
        tensor=self.transforms(image).to(self.device)
        with torch.inference_mode(): result=self.model([tensor])[0]
        detections=[]
        for box,label,score in zip(result["boxes"].cpu().tolist(),result["labels"].cpu().tolist(),result["scores"].cpu().tolist()):
            if label==self.DOG_COCO_LABEL and score>=self.threshold:
                detections.append({"bbox_xyxy":[round(float(v),2) for v in box],"detector_score":round(float(score),4),"class":"dog"})
        return {"status":"DETECTED" if detections else "NO_DOG_DETECTED","detections":detections,"model":"Faster R-CNN ResNet50 FPN COCO DEFAULT","threshold":self.threshold}
