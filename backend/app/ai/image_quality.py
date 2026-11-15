def assess_image(path):
    import cv2
    image=cv2.imread(str(path))
    if image is None: return {"valid":False,"reason":"Unreadable image"}
    h,w=image.shape[:2]
    if min(h,w)<96: return {"valid":False,"reason":"Minimum image dimension is 96 pixels","width":w,"height":h}
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    sharpness=float(cv2.Laplacian(gray,cv2.CV_64F).var())
    return {"valid":True,"width":w,"height":h,"sharpness_variance":round(sharpness,2),"blur_warning":sharpness<35}
