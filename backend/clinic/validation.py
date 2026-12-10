"""Shared input rules; only constrained fields receive format restrictions."""
import re
from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import RegexValidator
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

phone_validator = RegexValidator(r'\A09[0-9]{9}\Z', 'Enter exactly 11 digits starting with 09.')

class TextField(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail('invalid')
        return super().to_internal_value(data)

class PhoneField(TextField):
    def __init__(self, **kwargs):
        super().__init__(max_length=11, trim_whitespace=False, validators=[phone_validator], **kwargs)

class WholeNumberField(serializers.IntegerField):
    def to_internal_value(self, data):
        if isinstance(data, bool) or not re.fullmatch(r'-?[0-9]+', str(data)):
            raise serializers.ValidationError('Enter a whole number without decimals or letters.')
        return super().to_internal_value(data)

class MoneyField(serializers.DecimalField):
    def __init__(self, **kwargs):
        super().__init__(max_digits=12, decimal_places=2, min_value=Decimal('0.01'), **kwargs)

    def to_internal_value(self, data):
        if isinstance(data, bool) or not re.fullmatch(r'[0-9]+(?:\.[0-9]{1,2})?', str(data)):
            raise serializers.ValidationError('Enter a positive amount with at most two decimal places.')
        return super().to_internal_value(data)


def checked_password(password, user, field="new_password"):
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({field: exc.messages})


def validated(serializer_class, data):
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data
