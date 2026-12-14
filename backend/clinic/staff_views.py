from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.db import IntegrityError,transaction
from django.shortcuts import render,redirect,get_object_or_404
from django.views.decorators.http import require_POST
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import ValidationError
from .forms import CustomerRegistrationForm
from .customer_forms import AccountStateForm
from .models import User
from .web_views import role_page
from .catalog_views import page_context
from .serializers import StaffCreateSerializer
from .customer_views import errors
from . import services,staff_services

@role_page('owner')
def staff_accounts(request):
    form=CustomerRegistrationForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        data=form.cleaned_data
        serializer=StaffCreateSerializer(data={key:data[key] for key in ['email','first_name','last_name','phone']}|{'password':data['password1']})
        if serializer.is_valid():
            try:
                with transaction.atomic():
                    user=serializer.save();services.audit(request.user,'staff_account_created',user)
            except IntegrityError:form.add_error('email','An account with this email already exists.')
            else:
                messages.success(request,'Staff account created. Provide the account details privately to the staff member.');return redirect('staff-accounts')
        else:errors(form,serializer.errors)
    return render(request,'clinic/staff.html',page_context(request,form=form,staff=User.objects.filter(role='staff').order_by('last_name','first_name')))

@role_page('owner')
@require_POST
def staff_state(request,pk):
    get_object_or_404(User,pk=pk,role='staff')
    form=AccountStateForm(request.POST)
    if form.is_valid():
        staff_services.set_staff_state(actor=request.user,pk=pk,active=form.cleaned_data['state']=='active')
        messages.success(request,'Staff account status updated. Deactivated access is revoked immediately.')
    else:messages.error(request,'Choose activate or deactivate.')
    return redirect('staff-accounts')

@role_page('owner','staff','customer')
def change_password(request):
    form=PasswordChangeForm(request.user,request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        user=form.save();Token.objects.filter(user=user).delete();update_session_auth_hash(request,user)
        services.audit(user,'account_password_changed',user)
        messages.success(request,'Password changed. Other browser sessions and API access have been revoked.')
        return redirect('my-profile' if user.role=='customer' else 'clinic-dashboard')
    return render(request,'clinic/auth.html',{'form':form,'title':'Change password','submit_label':'Save new password','mode':'reset'})
