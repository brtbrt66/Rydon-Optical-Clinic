from django import forms
from .models import User
from .validation import phone_validator

class ProfileForm(forms.Form):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    phone = forms.CharField(required=False, max_length=11, min_length=11, strip=False, validators=[phone_validator], label='Mobile number (optional)', help_text='11 digits beginning with 09.', widget=forms.TextInput(attrs={'type':'tel','inputmode':'numeric','maxlength':11,'pattern':'09[0-9]{9}','placeholder':'09XXXXXXXXX'}))

class CustomerEditForm(ProfileForm):
    notes = forms.CharField(required=False,max_length=2000,label='Private clinic notes',help_text='Visible only to staff and the owner.',widget=forms.Textarea(attrs={'rows':4}))

class CustomerCreateForm(CustomerEditForm):
    email = forms.EmailField(max_length=150)
    field_order = ['first_name','last_name','email','phone','notes']
    def clean_email(self):
        email=self.cleaned_data['email'].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists. Search for the existing customer.')
        return email

class CustomerFilter(forms.Form):
    q=forms.CharField(required=False,max_length=150,label='Name, email or mobile number')
    status=forms.ChoiceField(required=False,choices=[('','All accounts'),('active','Active'),('inactive','Inactive')])

class AccountStateForm(forms.Form):
    state=forms.ChoiceField(choices=[('active','Activate'),('inactive','Deactivate')])
