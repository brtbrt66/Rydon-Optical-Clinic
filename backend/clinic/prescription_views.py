from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404,redirect,render
from django.views.decorators.http import require_POST
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from .models import Appointment,Prescription,PrescriptionTemplate
from .web_views import role_page
from .customer_views import errors
from .prescription_forms import TemplateForm,RuleFormSet,PrescriptionForm
from .prescription_preset import initial_fields
from . import prescription_services

def context(request,**values): return {'is_owner':request.user.role=='owner','workspace':'prescriptions',**values}

@role_page('owner')
def setup(request):
    latest=PrescriptionTemplate.objects.first()
    initial=[]
    for field in latest.fields if latest else initial_fields():
        initial.append({**field,'options':'\n'.join(field.get('choices',[]))})
    form=TemplateForm(request.POST if request.method=='POST' else None,initial={'name':latest.name if latest else 'Rydon Eyeglass Prescription'})
    rules=RuleFormSet(request.POST if request.method=='POST' else None,initial=initial,prefix='fields')
    if request.method=='POST':
        valid=form.is_valid();valid_rules=rules.is_valid()
        if valid and valid_rules:
            fields=[field.rule() for field in rules if field.cleaned_data and not field.cleaned_data.get('DELETE')]
            prescription_services.approve_template(actor=request.user,name=form.cleaned_data['name'],fields=fields)
            messages.success(request,'Clinic prescription form approved. New drafts use this version; existing records keep their original form.')
            return redirect('prescription-list')
    return render(request,'clinic/prescriptions/setup.html',context(request,form=form,rules=rules,latest=latest))

@role_page('owner','staff')
def prescription_list(request):
    owner=request.user.role=='owner';q=request.GET.get('q','')[:150];status=request.GET.get('status','')
    query=Prescription.objects.select_related('appointment__customer','form_template').order_by('-updated_at','-pk')
    if not owner or status=='finalized': query=query.filter(finalized_at__isnull=False)
    elif status=='draft': query=query.filter(finalized_at__isnull=True)
    if q: query=query.filter(Q(appointment__customer__first_name__icontains=q)|Q(appointment__customer__last_name__icontains=q)|Q(appointment__customer__email__icontains=q))
    eligible=Appointment.objects.none()
    if owner:
        eligible=Appointment.objects.filter(service='eye_exam',status='completed',prescription__isnull=True).select_related('customer').order_by('-starts_at')
        if q: eligible=eligible.filter(Q(customer__first_name__icontains=q)|Q(customer__last_name__icontains=q)|Q(customer__email__icontains=q))
    params=request.GET.copy();params.pop('page',None)
    return render(request,'clinic/prescriptions/list.html',context(request,page=Paginator(query,20).get_page(request.GET.get('page')),eligible=Paginator(eligible,10).get_page(request.GET.get('exam_page')),q=q,status=status,latest=PrescriptionTemplate.objects.first(),filter_query=params.urlencode()))

@role_page('owner')
def prescription_edit(request,appointment_id):
    appointment=get_object_or_404(Appointment.objects.select_related('customer'),pk=appointment_id,service='eye_exam',status='completed')
    prescription=Prescription.objects.select_related('form_template').filter(appointment=appointment).first()
    if prescription and prescription.finalized_at: return redirect('prescription-review',pk=prescription.pk)
    template=prescription.form_template if prescription and prescription.form_template_id else PrescriptionTemplate.objects.first()
    if not template:
        messages.info(request,'Configure and approve the clinic prescription form before entering records.');return redirect('prescription-setup')
    if request.method=='POST' and request.POST.get('template_id')!=str(template.pk):
        messages.error(request,'The prescription form changed. Reload and review the current version.');return redirect('prescription-edit',appointment_id=appointment_id)
    initial={'revision':prescription.revision if prescription else 0,**(prescription.details if prescription else {})}
    if not prescription:
        initial.update(date=timezone.localtime(appointment.starts_at).date(),patient_name=appointment.customer.get_full_name(),contact_number=appointment.customer.phone,optometrist=request.user.get_full_name())
    form=PrescriptionForm(request.POST if request.method=='POST' else None,template=template,initial=initial)
    if request.method=='POST' and form.is_valid():
        data={field['key']:form.cleaned_data[field['key']] for field in template.fields}
        try: saved=prescription_services.save(appointment=appointment,details=data,actor=request.user,template_id=template.pk,revision=form.cleaned_data['revision'])
        except ValidationError as exc: errors(form,exc.detail)
        else:
            messages.success(request,'Draft saved. Review it before finalizing.');return redirect('prescription-review',pk=saved.pk)
    return render(request,'clinic/prescriptions/edit.html',context(request,form=form,appointment=appointment,template=template,prescription=prescription))

@role_page('owner','staff')
def review(request,pk):
    query=Prescription.objects.select_related('appointment__customer','recorded_by','form_template')
    if request.user.role!='owner': query=query.filter(finalized_at__isnull=False)
    prescription=get_object_or_404(query,pk=pk)
    return render(request,'clinic/prescriptions/review.html',context(request,prescription=prescription,**prescription_services.display_context(prescription)))

@role_page('owner')
@require_POST
def finalize(request,pk):
    prescription=get_object_or_404(Prescription.objects.select_related('appointment','form_template'),pk=pk)
    try:
        revision=int(request.POST.get('revision',''))
        if request.POST.get('confirm')!='on': raise ValidationError('Confirm that you reviewed this prescription before finalizing.')
        prescription_services.save(appointment=prescription.appointment,details=prescription.details,actor=request.user,finalize=True,template_id=prescription.form_template_id,revision=revision)
    except (ValueError,ValidationError) as exc:
        messages.error(request,' '.join(f'{key}: {value}' for key,value in exc.detail.items()) if isinstance(exc,ValidationError) and isinstance(exc.detail,dict) else str(exc))
    else: messages.success(request,'Prescription finalized. It is now read only and visible to the customer and clinic staff.')
    return redirect('prescription-review',pk=pk)
