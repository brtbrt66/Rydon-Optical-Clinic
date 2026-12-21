from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render

from .models import AcceptanceCheck, DurationApproval, PrescriptionTemplate, Product
from .services import audit, slot_minutes
from .web_views import role_page

TASKS = {
    'access': 'Customer and staff portals reject the wrong role and protect private records',
    'booking': 'Book, reschedule and cancel within approved hours without overlaps',
    'exam': 'Complete an exam, approve the form, finalize and print a prescription',
    'stock': 'Verify opening counts, prices and targets against the physical inventory',
    'holds': 'Hold a frame, block a second buyer, sell or release it and reconcile stock',
    'review': 'Verify Gemini ranking, explanations, local fallback and owner decisions',
    'sale': 'Check partial cash, GCash balance, receipt, pickup and daily report',
    'recovery': 'Restore database and images separately, then verify records and elapsed time',
    'usability': 'Complete phone, keyboard and desktop tasks with clinic participants',
}


class DurationForm(forms.Form):
    minutes = forms.IntegerField(min_value=1, max_value=600, label='Minutes per appointment')
    confirmed = forms.BooleanField(label='I approve this duration for new bookings and reschedules.')


class AcceptanceForm(forms.Form):
    task = forms.ChoiceField(choices=list(TASKS.items()))
    version = forms.RegexField(regex=r'^[a-zA-Z0-9._-]+$', max_length=64, label='Build or commit tested')
    result = forms.ChoiceField(choices=[('pass','Pass'),('fail','Fail'),('blocked','Blocked')])
    observation = forms.CharField(max_length=500, widget=forms.Textarea(attrs={'rows':3}),
                                  label='Evaluator role, observed result and any defect (no patient or account details)')
    confirmed = forms.BooleanField(label='I confirm this entry reflects an actual clinic test.')


@role_page('owner')
def setup(request):
    action = request.POST.get('action')
    duration = DurationForm(request.POST if action == 'duration' else None, initial={'minutes':slot_minutes()})
    check = AcceptanceForm(request.POST if action == 'test' else None, auto_id='test_%s')
    if duration.is_valid():
        with transaction.atomic():
            record = DurationApproval.objects.create(approved_by=request.user, minutes=duration.cleaned_data['minutes'])
            audit(request.user, 'duration_approved', record)
        messages.success(request, 'Duration approved. Existing appointments keep their times.')
        return redirect('clinic-setup')
    if check.is_valid():
        with transaction.atomic():
            values = {k:v for k,v in check.cleaned_data.items() if k != 'confirmed'}
            record = AcceptanceCheck.objects.create(actor=request.user, **values)
            audit(request.user, 'acceptance_recorded', record)
        messages.success(request, 'Clinic test recorded.')
        return redirect('clinic-setup')
    stock = Product.objects.filter(active=True).exclude(category='prescription_lens')
    latest = {}
    for entry in AcceptanceCheck.objects.order_by('-pk'):
        latest.setdefault(entry.task, entry)
    return render(request, 'clinic/setup.html', {
        'is_owner':True, 'workspace':'setup', 'duration':duration, 'check':check,
        'approved':DurationApproval.objects.order_by('-pk').first(), 'rx':PrescriptionTemplate.objects.first(),
        'stock_count':stock.count(), 'missing':stock.filter(target_stock=0).count(),
        'tasks':[(label,latest.get(key)) for key,label in TASKS.items()],
        'history':AcceptanceCheck.objects.order_by('-pk')[:30],
    })
