def compare_before_after(metric,treatment_name,before_value,after_value,before_unit=None,after_unit=None):
    if before_unit and after_unit and before_unit!=after_unit: raise ValueError("Before/after values must use the same unit")
    before=float(before_value); after=float(after_value)
    return {"metric":metric,"treatment_name":treatment_name,"before_value":before,"after_value":after,"unit":before_unit or after_unit,"absolute_change":round(after-before,4),"percentage_change":round(((after-before)/abs(before))*100,3) if before else None,"interpretation":"Descriptive before/after comparison only. Temporal association does not establish treatment causation; veterinarian review is required."}
