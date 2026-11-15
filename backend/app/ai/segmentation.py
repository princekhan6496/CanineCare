def segment_foreground(image_bgr):
    """Optional GrabCut foreground mask; not a dog-specific semantic segmentation model."""
    import cv2
    import numpy as np
    if image_bgr is None or image_bgr.ndim!=3: raise ValueError("Expected a colour image")
    h,w=image_bgr.shape[:2]
    if min(h,w)<40: raise ValueError("Image is too small for foreground segmentation")
    mask=np.zeros((h,w),np.uint8); bg=np.zeros((1,65),np.float64); fg=np.zeros((1,65),np.float64)
    margin=max(1,int(min(h,w)*0.04)); rect=(margin,margin,max(1,w-2*margin),max(1,h-2*margin))
    cv2.grabCut(image_bgr,mask,rect,bg,fg,3,cv2.GC_INIT_WITH_RECT)
    return np.where((mask==cv2.GC_FGD)|(mask==cv2.GC_PR_FGD),255,0).astype(np.uint8)
