def hsv_histogram_96(image_bgr):
    """Optional secondary descriptor: 4x4x6 HSV histogram (96 bins), never an identity model."""
    import cv2
    import numpy as np
    hsv=cv2.cvtColor(image_bgr,cv2.COLOR_BGR2HSV)
    hist=cv2.calcHist([hsv],[0,1,2],None,[4,4,6],[0,180,0,256,0,256]).flatten().astype(float)
    total=float(hist.sum())
    if total: hist/=total
    return hist.tolist()
