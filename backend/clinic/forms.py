from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from .models import CustomerRecord, User
from .validation import phone_validator


class LoginForm(forms.Form):
    email = forms.EmailField(max_length=150, widget=forms.EmailInput(attrs={'autocomplete': 'username'}))
    password = forms.CharField(max_length=128, strip=False, widget=forms.PasswordInput(attrs={'autocomplete': 'current-password'}))

    def __init__(self, *args, request=None, team=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = request
        self.team = team
        self.user = None

    def clean(self):
        data = super().clean()
        if 'email' in data and 'password' in data:
            user = authenticate(self.request, email=data['email'].lower(), password=data['password'])
            allowed = [User.Role.OWNER, User.Role.STAFF] if self.team else [User.Role.CUSTOMER]
            if user is None or user.role not in allowed:
                raise ValidationError('The email or password is incorrect for this login.')
            self.user = user
        return data


class CustomerRegistrationForm(forms.Form):
    first_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'autocomplete': 'given-name'}))
    last_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={'autocomplete': 'family-name'}))
    email = forms.EmailField(max_length=150, widget=forms.EmailInput(attrs={'autocomplete': 'email'}))
    phone = forms.CharField(required=False, max_length=11, min_length=11, strip=False, validators=[phone_validator], label='Mobile number (optional)', widget=forms.TextInput(attrs={'type': 'tel', 'inputmode': 'numeric', 'pattern': '09[0-9]{9}', 'maxlength': 11, 'placeholder': '09XXXXXXXXX', 'autocomplete': 'tel-national'}))
    password1 = forms.CharField(label='Password', max_length=128, strip=False, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}), help_text='Use at least 10 characters. Avoid common passwords and personal information.')
    password2 = forms.CharField(label='Confirm password', max_length=128, strip=False, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    def clean_email(self):
        email = self.cleaned_data['email'].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError('An account with this email already exists.')
        return email

    def clean(self):
        data = super().clean()
        if data.get('password1') != data.get('password2'):
            self.add_error('password2', 'The passwords do not match.')
        if data.get('password1'):
            user = User(email=data.get('email', ''), first_name=data.get('first_name', ''), last_name=data.get('last_name', ''))
            try:
                validate_password(data['password1'], user)
            except ValidationError as exc:
                self.add_error('password1', exc)
        return data

    @transaction.atomic
    def save(self):
        data = self.cleaned_data
        user = User.objects.create_user(username=data['email'], email=data['email'], first_name=data['first_name'], last_name=data['last_name'], phone=data.get('phone',''), password=data['password1'], role=User.Role.CUSTOMER)
        CustomerRecord.objects.create(user=user)
        return user
