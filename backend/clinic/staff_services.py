from django.db import transaction
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import PermissionDenied,NotFound
from .models import User
from .services import audit

@transaction.atomic
def set_staff_state(*,actor,pk,active):
    if actor.role!='owner' or not actor.is_active:raise PermissionDenied()
    user=User.objects.select_for_update().filter(pk=pk,role='staff').first()
    if not user:raise NotFound()
    if user.is_active!=active:
        user.is_active=active
        if not active:
            user.session_version+=1;Token.objects.filter(user=user).delete()
        user.save(update_fields=['is_active','session_version'])
        audit(actor,'staff_account_state_changed',user,changed_fields=['is_active'])
    return user
