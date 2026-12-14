from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError as FormError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError,PermissionDenied
from .models import Appointment,Prescription,PrescriptionTemplate
from .prescription_forms import input_field
from .services import audit

def validate_details(template,details,finalize):
    if not isinstance(details,dict): raise ValidationError({'details':'Enter prescription fields as an object.'})
    rules={x['key']:x for x in template.fields}
    if set(details)-set(rules): raise ValidationError({'details':'Unrecognized fields. Reload the clinic prescription form.'})
    cleaned={};errors={}
    for key,rule in rules.items():
        value=details.get(key)
        if value is not None and (isinstance(value,(dict,list,bool)) or len(str(value))>2000):
            errors[key]='Enter a valid value.';continue
        if rule['kind']=='integer' and value not in [None,'']:
            import re
            if not re.fullmatch(r'-?[0-9]+',str(value)):
                errors[key]='Enter a whole number.';continue
        try: value=input_field(rule,required=finalize).clean(value)
        except FormError as exc: errors[key]=exc.messages;continue
        if value not in [None,'']:
            cleaned[key]=str(value) if isinstance(value,(Decimal,date)) else value
    if errors: raise ValidationError(errors)
    if finalize and not cleaned: raise ValidationError({'details':'Enter prescription details before finalizing.'})
    return cleaned

@transaction.atomic
def save(*,appointment,details,actor,finalize=False,template_id=None,revision=None):
    if actor.role!='owner' or not actor.is_active: raise PermissionDenied('Only the owner/optometrist can record a prescription.')
    # The appointment lock also serializes creation when no prescription exists yet.
    appointment=Appointment.objects.select_for_update().get(pk=appointment.pk)
    if appointment.service!='eye_exam' or appointment.status!='completed': raise ValidationError('A completed eye examination is required.')
    existing=Prescription.objects.select_for_update().filter(appointment=appointment).first()
    if existing and existing.finalized_at: raise ValidationError('A finalized prescription is locked.')
    if existing and revision != existing.revision: raise ValidationError({'revision':'This draft changed. Reload and review the latest version.'})
    if not existing and revision not in [None,0]: raise ValidationError({'revision':'Reload the new prescription form.'})
    template=existing.form_template if existing and existing.form_template_id else None
    if template_id and template and template.pk!=template_id: raise ValidationError({'template_id':'This draft uses a different form version.'})
    if not template:
        template=PrescriptionTemplate.objects.filter(pk=template_id).first() if template_id else PrescriptionTemplate.objects.first()
    if not template: raise ValidationError({'template_id':'The owner must configure and approve the clinic prescription form first.'})
    cleaned=validate_details(template,details,finalize)
    prescription=existing or Prescription(appointment=appointment,recorded_by=actor)
    prescription.form_template=template;prescription.details=cleaned;prescription.revision+=1
    if finalize: prescription.finalized_at=timezone.now()
    prescription.save()
    audit(actor,'prescription_finalized' if finalize else 'prescription_drafted',prescription)
    return prescription

@transaction.atomic
def approve_template(*,actor,name,fields):
    if actor.role!='owner' or not actor.is_active: raise PermissionDenied()
    template=PrescriptionTemplate.objects.create(name=name,fields=fields,approved_by=actor)
    audit(actor,'prescription_form_approved',template)
    return template

def display_rows(prescription):
    if prescription.form_template_id:
        return [(rule['label'],prescription.details.get(rule['key'],'—')) for rule in prescription.form_template.fields]
    from .customer_views import prescription_rows
    return prescription_rows(prescription.details)


def display_context(prescription):
    rows=display_rows(prescription)
    refraction=[]
    eye_keys=['od_sph','od_cyl','od_axis','od_add','os_sph','os_cyl','os_axis','os_add']
    if prescription.form_template_id and set(eye_keys).issubset({field['key'] for field in prescription.form_template.fields}):
        rows=[(field['label'],prescription.details.get(field['key'],'—')) for field in prescription.form_template.fields if field['key'] not in eye_keys]
        for prefix,label in [('od','OD (Right)'),('os','OS (Left)')]:
            refraction.append({'eye':label,'values':[prescription.details.get(prefix+'_'+key,'—') for key in ['sph','cyl','axis','add']]})
    return {'details':rows,'refraction':refraction}
