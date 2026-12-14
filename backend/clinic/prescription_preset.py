"""Field labels transcribed from the blank Rydon form supplied by the clinic."""
FIELDS=[('date','Date','date'),('company_name','Company name','text'),('patient_name',"Patient’s name",'text'),('contact_number','Contact number','phone'),('age','Age','integer'),('od_sph','OD (Right) — Sph','decimal'),('od_cyl','OD (Right) — Cyl','decimal'),('od_axis','OD (Right) — Axis','integer'),('od_add','OD (Right) — Add','decimal'),('os_sph','OS (Left) — Sph','decimal'),('os_cyl','OS (Left) — Cyl','decimal'),('os_axis','OS (Left) — Axis','integer'),('os_add','OS (Left) — Add','decimal'),('pd','PD (mm)','decimal'),('lens_type','Type of lens','text'),('frame','Frame','text'),('optometrist','Optometrist','text')]

def initial_fields():
    return [{'key':key,'label':label,'kind':kind,'required':key in ['date','patient_name','optometrist'],'precision':2} for key,label,kind in FIELDS]
