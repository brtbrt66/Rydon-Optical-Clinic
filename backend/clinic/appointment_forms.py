from datetime import datetime, time
from django import forms
from django.utils import timezone
from .models import Appointment, User, Product
from .validation import phone_validator
from .services import available_slots


class CustomerChoice(forms.ModelChoiceField):
    def label_from_instance(self, user):
        return f'{user.get_full_name() or user.email} · {user.email}'


class BookingForm(forms.Form):
    preferred_products = forms.ModelMultipleChoiceField(queryset=Product.objects.none(), required=False, label="Preferred frames (optional)", help_text="Preferences help staff prepare; they do not reserve stock.")
    service = forms.ChoiceField(choices=Appointment.Service.choices)
    date = forms.DateField(widget=forms.DateInput(attrs={'type':'date'}))
    time = forms.ChoiceField(choices=[], label='Available time')
    note = forms.CharField(required=False, max_length=2000, widget=forms.Textarea(attrs={'rows':3}), label='Note to the clinic (optional)')

    def __init__(self, *args, customer=None, appointment=None, **kwargs):
        super().__init__(*args, **kwargs)
        from .catalog_services import visible_products
        self.fields['preferred_products'].queryset = visible_products().order_by('name')
        self.fields['preferred_products'].label_from_instance = lambda p: f'{p.name} · {p.color} {p.size} · {p.sku}'
        if appointment:
            self.fields.pop('preferred_products')
        self.fields['date'].widget.attrs['min'] = timezone.localdate().isoformat()
        self.initial.setdefault('date', timezone.localdate().isoformat())
        self.initial.setdefault('service', Appointment.Service.EYE_EXAM)
        if appointment:
            self.initial['service'] = appointment.service
        values = self.data if self.is_bound else self.initial
        service = appointment.service if appointment else values.get('service', Appointment.Service.EYE_EXAM)
        self.fields['time'].choices = [('', 'Select an available time')]
        try:
            if service not in Appointment.Service.values:
                raise forms.ValidationError('Choose a valid service.')
            day = forms.DateField().clean(values.get('date'))
            slots = available_slots(day, service, customer=customer, exclude_id=appointment.pk if appointment else None)
            self.fields['time'].choices += [(s.strftime('%H:%M'), s.strftime('%I:%M %p').lstrip('0')) for s in slots]
        except (forms.ValidationError, ValueError, TypeError):
            pass
        if appointment:
            self.fields['service'].initial = appointment.service
            self.fields['service'].disabled = True

    def clean_date(self):
        day = self.cleaned_data['date']
        if day < timezone.localdate():
            raise forms.ValidationError('Choose today or a future date.')
        return day

    @property
    def start(self):
        return timezone.make_aware(datetime.combine(self.cleaned_data['date'], time.fromisoformat(self.cleaned_data['time'])))


class WalkInForm(BookingForm):
    customer = CustomerChoice(queryset=User.objects.none(), required=False, empty_label='Create a new customer record')
    first_name = forms.CharField(max_length=150, required=False, label='New customer: first name')
    last_name = forms.CharField(max_length=150, required=False, label='New customer: last name')
    email = forms.EmailField(max_length=150, required=False, label='New customer: email')
    phone = forms.CharField(max_length=11, required=False, strip=False, validators=[phone_validator], label='New customer: mobile number (optional)', widget=forms.TextInput(attrs={'type':'tel', 'maxlength':11, 'inputmode':'numeric','pattern':'09[0-9]{9}'}))

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['customer'].queryset = User.objects.filter(role='customer',is_active=True).order_by('last_name','first_name')
        self.order_fields(['customer','first_name','last_name','email','phone','service','date','time','note'])

    def clean(self):
        data = super().clean()
        if not data.get('customer'):
            for field in ['first_name','last_name','email']:
                if not data.get(field):
                    self.add_error(field,'Required when creating a new customer record.')
            if data.get('email'):
                data['email'] = data['email'].lower()
                if User.objects.filter(email__iexact=data['email']).exists():
                    self.add_error('email','This email already exists. Select the existing customer.')
        return data


class CancelForm(forms.Form):
    reason = forms.CharField(max_length=2000, required=False, widget=forms.Textarea(attrs={'rows':3}), label='Reason (optional)')


class AppointmentFilter(forms.Form):
    date = forms.DateField(required=False, widget=forms.DateInput(attrs={'type':'date'}))
    status = forms.ChoiceField(required=False, choices=[('','All statuses')]+list(Appointment.Status.choices))
    q = forms.CharField(max_length=150, required=False, label='Search customer', widget=forms.TextInput(attrs={'placeholder':'Name or email'}))
