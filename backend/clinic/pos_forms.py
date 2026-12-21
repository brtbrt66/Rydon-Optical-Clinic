from django import forms
from django.db.models import Q
from decimal import Decimal
from django.forms import formset_factory,BaseFormSet
from .models import User,Product,Prescription
from .appointment_forms import CustomerChoice
from .serializers import PaymentInput
from .validation import validated
from rest_framework.exceptions import ValidationError

class SaleForm(forms.Form):
    customer=CustomerChoice(queryset=User.objects.filter(role='customer',is_active=True).order_by('last_name','first_name'))
    prescription=forms.ModelChoiceField(queryset=Prescription.objects.none(),required=False,empty_label='Use latest finalized prescription when required')
    submission_key=forms.UUIDField(widget=forms.HiddenInput)
    def __init__(self,*args,customer=None,**kwargs):
        super().__init__(*args,**kwargs)
        if customer:
            self.fields['prescription'].queryset=Prescription.objects.filter(appointment__customer=customer,finalized_at__isnull=False).select_related('appointment').order_by('-finalized_at')
        self.fields['prescription'].label_from_instance=lambda rx:f'Prescription #{rx.pk} · Eye exam {rx.appointment.starts_at:%Y-%m-%d}'

class ProductChoice(forms.ModelChoiceField):
    def label_from_instance(self,p):
        return f'{p.sku} · {p.name} {p.color} {p.size} · ₱{p.price} · '+('Made to order' if p.available_to_order else f'{p.available_quantity} available · {p.reserved_quantity} reserved')

class SaleItemForm(forms.Form):
    product=ProductChoice(queryset=Product.objects.filter(active=True).filter(Q(catalog_category__active=True)|Q(catalog_category__isnull=True)).order_by('name'))
    quantity=forms.IntegerField(min_value=1,max_value=2147483647,initial=1)

class ItemSet(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):return
        ids=[row.cleaned_data['product'].pk for row in self.forms if row.cleaned_data and not row.cleaned_data.get('DELETE')]
        if len(ids)!=len(set(ids)):raise forms.ValidationError('List each product once and set its total quantity.')

ItemFormSet=formset_factory(SaleItemForm,formset=ItemSet,extra=0,min_num=1,max_num=30,validate_min=True,validate_max=True,absolute_max=40,can_delete=True)

class PaymentForm(forms.Form):
    method=forms.ChoiceField(choices=[('cash','Cash'),('gcash','GCash')])
    amount=forms.DecimalField(min_value=Decimal('0.01'),max_digits=12,decimal_places=2,label='Amount paid (₱)')
    cash_tendered=forms.DecimalField(required=False,min_value=Decimal('0.01'),max_digits=12,decimal_places=2,label='Cash tendered (₱)')
    gcash_reference=forms.CharField(required=False,max_length=100,label='GCash transaction reference')
    submission_key=forms.UUIDField(widget=forms.HiddenInput)
    def clean(self):
        data=super().clean()
        if self.errors:return data
        values={key:str(value) if key in ['amount','cash_tendered'] else value for key,value in data.items() if value is not None}
        try:
            validated(PaymentInput,values)
            if data['method']=='cash' and (data.get('cash_tendered') is None or data['cash_tendered']<data['amount']):self.add_error('cash_tendered','Cash tendered must cover the payment.')
            if data['method']=='cash' and data.get('gcash_reference'):self.add_error('gcash_reference','Not used for cash payments.')
            if data['method']=='gcash' and not data.get('gcash_reference'):self.add_error('gcash_reference','Enter the GCash reference.')
            if data['method']=='gcash' and data.get('cash_tendered') is not None:self.add_error('cash_tendered','Not used for GCash payments.')
        except ValidationError as exc:self.add_error(None,str(exc.detail))
        return data
