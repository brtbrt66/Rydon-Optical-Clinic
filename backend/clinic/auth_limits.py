"""Database-backed limits shared across workers; stored keys are digests."""
import hashlib,time
from django.conf import settings
from django.db import transaction
from django.http import JsonResponse,HttpResponse
from django.utils.crypto import salted_hmac
from .models import AuthWindow

@transaction.atomic
def consume(scope,identity,limit,seconds):
    bucket=int(time.time())//seconds
    key=salted_hmac('clinic.auth.rate',f'{scope}:{identity}:{bucket}',algorithm='sha256').hexdigest()
    row,_=AuthWindow.objects.get_or_create(key=key)
    row=AuthWindow.objects.select_for_update().get(pk=row.pk)
    if row.attempts>=limit:return False
    row.attempts+=1;row.save(update_fields=['attempts']);return True

class AuthenticationLimits:
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):
        if request.method=='POST' and getattr(settings,'AUTH_LIMITS_ENABLED',True):
            path=request.path
            group='login' if path in ['/login/','/clinic/login/','/api/auth/customer/login/','/api/auth/team/login/'] else ('reset' if path=='/forgot-password/' or path.startswith('/api/auth/password-reset/') else ('register' if path in ['/register/','/api/auth/customer/register/'] else None))
            if group:
                # Default REMOTE_ADDR is server supplied. A trusted deployment proxy
                # may configure a header that it overwrites; never trust arbitrary XFF.
                header=getattr(settings,'AUTH_TRUSTED_CLIENT_IP_META','')
                identity=request.META.get(header) if header else request.META.get('REMOTE_ADDR','unknown')
                limit,seconds={'login':(50,900),'reset':(5,3600),'register':(10,3600)}[group]
                if not consume(group,str(identity),limit,seconds):
                    response=JsonResponse({'detail':'Too many attempts. Please try again later.'},status=429) if path.startswith('/api/') else HttpResponse('Too many attempts. Please try again later.',status=429,content_type='text/plain')
                    response['Retry-After']=str(seconds);return response
        response=self.get_response(request)
        response['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
        return response
