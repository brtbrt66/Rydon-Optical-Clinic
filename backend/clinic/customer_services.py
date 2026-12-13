"""Validated customer writes shared by the web pages and API."""
import secrets
from django.db import transaction, IntegrityError
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import PermissionDenied, NotFound, ValidationError
from .models import User, CustomerRecord
from .serializers import CustomerInput, CustomerUpdateInput, ProfileInput
from .validation import validated
from .services import audit

TEAM = ('staff', 'owner')

@transaction.atomic
def create_customer(*, actor, data):
    if not actor.is_active or actor.role not in TEAM:
        raise PermissionDenied()
    values = validated(CustomerInput, data)
    notes = values.pop('notes', '')
    try:
        with transaction.atomic():
            user = User(username=values['email'], role='customer', **values)
            user.set_password(secrets.token_urlsafe(48))
            user.save()
            record = CustomerRecord.objects.create(user=user, notes=notes)
    except IntegrityError as exc:
        raise ValidationError({'email':'An account with this email already exists.'}) from exc
    audit(actor, 'customer_record_created', record, changed_fields=list(values)+['notes'])
    return record

@transaction.atomic
def update_customer(*, actor, customer_id, data):
    if not actor.is_active or (actor.role not in TEAM and actor.pk != customer_id):
        raise PermissionDenied()
    user = User.objects.select_for_update().filter(pk=customer_id, role='customer').first()
    if user is None:
        raise NotFound()
    values = validated(CustomerUpdateInput if actor.role in TEAM else ProfileInput, data)
    record, _ = CustomerRecord.objects.get_or_create(user=user)
    changed = []
    for field in ('first_name','last_name','phone','is_active'):
        if field in values and getattr(user,field) != values[field]:
            setattr(user,field,values[field]);changed.append(field)
    fields = changed.copy()
    if 'is_active' in changed and not user.is_active:
        user.session_version += 1
        fields.append('session_version')
        Token.objects.filter(user=user).delete()
    if fields:
        user.save(update_fields=fields)
    if 'notes' in values and record.notes != values['notes']:
        record.notes=values['notes'];changed.append('notes')
    if changed:
        record.save(update_fields=['notes','updated_at'])
        audit(actor,'customer_record_updated' if actor.role in TEAM else 'customer_profile_updated',record,changed_fields=changed)
    return record
