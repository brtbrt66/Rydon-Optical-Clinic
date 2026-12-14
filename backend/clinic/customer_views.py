from decimal import Decimal
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from rest_framework.exceptions import ValidationError
from . import customer_services
from .customer_forms import ProfileForm, CustomerCreateForm, CustomerEditForm, CustomerFilter, AccountStateForm
from .models import User, CustomerRecord, Appointment, Order, Payment, Prescription, AuditEvent
from .web_views import role_page

TEAM=('staff','owner')
ALL=('customer',*TEAM)

def errors(form,detail):
    if isinstance(detail,dict):
        for key,value in detail.items():
            form.add_error(key if key in form.fields else None,' '.join(map(str,value)) if isinstance(value,list) else str(value))
    else:
        form.add_error(None,str(detail))

@role_page(*TEAM)
def customer_list(request):
    query=User.objects.filter(role='customer').order_by('last_name','first_name','pk')
    form=CustomerFilter(request.GET)
    if form.is_valid():
        for term in form.cleaned_data['q'].split():
            query=query.filter(Q(first_name__icontains=term)|Q(last_name__icontains=term)|Q(email__icontains=term)|Q(phone__icontains=term))
        if form.cleaned_data['status']:
            query=query.filter(is_active=form.cleaned_data['status']=='active')
    else:
        query=query.none()
    params=request.GET.copy();params.pop('page',None)
    return render(request,'clinic/customers/list.html',{'form':form,'page':Paginator(query,20).get_page(request.GET.get('page')),'filter_query':params.urlencode()})

@role_page(*TEAM)
def customer_create(request):
    form=CustomerCreateForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try:
            record=customer_services.create_customer(actor=request.user,data=form.cleaned_data)
        except ValidationError as exc:
            errors(form,exc.detail)
        else:
            messages.success(request,'Customer created. They can set their password through Forgot password once clinic email is configured.')
            return redirect('customer-detail',pk=record.user_id)
    return render(request,'clinic/customers/form.html',{'form':form,'team':True,'creating':True,'title':'Add customer'})

def profile_context(request,customer,team):
    record=CustomerRecord.objects.filter(user=customer).first()
    total=Order.objects.filter(customer=customer).aggregate(value=Sum('total'))['value'] or Decimal('0.00')
    paid=Payment.objects.filter(order__customer=customer).aggregate(value=Sum('amount'))['value'] or Decimal('0.00')
    tabs=[('appointments','Appointments'),('prescriptions','Prescriptions'),('orders','Orders'),('payments','Payments')]
    if team: tabs.append(('activity','Record activity'))
    selected=request.GET.get('tab','appointments')
    if selected not in dict(tabs): selected='appointments'
    if selected=='appointments': query=Appointment.objects.filter(customer=customer).order_by('-starts_at','-pk')
    elif selected=='orders': query=Order.objects.filter(customer=customer).annotate(amount_paid=Sum('payments__amount')).order_by('-created_at','-pk')
    elif selected=='payments': query=Payment.objects.filter(order__customer=customer).order_by('-created_at','-pk')
    elif selected=='prescriptions': query=Prescription.objects.filter(appointment__customer=customer,finalized_at__isnull=False).select_related('appointment').order_by('-finalized_at','-pk')
    else:
        scope=Q(object_type='User',object_id=customer.pk)
        if record: scope|=Q(object_type='CustomerRecord',object_id=record.pk)
        query=AuditEvent.objects.filter(scope).select_related('actor').order_by('-created_at','-pk')
    page=Paginator(query,15).get_page(request.GET.get('page'))
    for row in page:
        if selected=='orders':
            row.display_paid=row.amount_paid or Decimal('0.00');row.display_balance=row.total-row.display_paid
        elif selected=='activity':
            row.action_label=row.action.replace('_',' ').capitalize();row.fields_label=', '.join(x.replace('_',' ') for x in row.changed_fields)
    return {'customer':customer,'record':record if team else None,'team':team,'tabs':tabs,'selected':selected,'page':page,'total':total,'paid':paid,'balance':total-paid}

@role_page(*TEAM)
def customer_detail(request,pk):
    return render(request,'clinic/customers/profile.html',profile_context(request,get_object_or_404(User,pk=pk,role='customer'),True))

@role_page('customer')
def my_profile(request):
    return render(request,'clinic/customers/profile.html',profile_context(request,request.user,False))

def edit(request,customer,team):
    record=CustomerRecord.objects.filter(user=customer).first()
    initial={key:getattr(customer,key) for key in ('first_name','last_name','phone')}
    if team: initial['notes']=record.notes if record else ''
    form=(CustomerEditForm if team else ProfileForm)(request.POST if request.method=='POST' else None,initial=initial)
    if request.method=='POST' and form.is_valid():
        try:
            customer_services.update_customer(actor=request.user,customer_id=customer.pk,data=form.cleaned_data)
        except ValidationError as exc: errors(form,exc.detail)
        else:
            messages.success(request,'Customer record updated.' if team else 'Your profile has been updated.')
            return redirect('customer-detail',pk=customer.pk) if team else redirect('my-profile')
    return render(request,'clinic/customers/form.html',{'form':form,'customer':customer,'team':team,'title':'Edit customer record' if team else 'Edit my profile'})

@role_page(*TEAM)
def customer_edit(request,pk): return edit(request,get_object_or_404(User,pk=pk,role='customer'),True)

@role_page('customer')
def my_profile_edit(request): return edit(request,request.user,False)

@role_page(*TEAM)
@require_POST
def customer_state(request,pk):
    get_object_or_404(User,pk=pk,role='customer')
    form=AccountStateForm(request.POST)
    if form.is_valid():
        active=form.cleaned_data['state']=='active'
        customer_services.update_customer(actor=request.user,customer_id=pk,data={'is_active':active})
        messages.success(request,'Account activated. The customer must sign in again.' if active else 'Account deactivated. Existing access is revoked; records and appointments are retained.')
    else: messages.error(request,'Select activate or deactivate.')
    return redirect('customer-detail',pk=pk)

@role_page(*ALL)
def order_detail(request,pk):
    query=Order.objects.select_related('customer').prefetch_related('items__product','payments')
    if request.user.role=='customer': query=query.filter(customer=request.user)
    order=get_object_or_404(query,pk=pk)
    payments=list(order.payments.all());paid=sum((p.amount for p in payments),Decimal('0.00'))
    items=list(order.items.all())
    for item in items: item.line_total=item.unit_price*item.quantity
    return render(request,'clinic/customers/order.html',{'order':order,'items':items,'payments':payments,'paid':paid,'balance':order.total-paid,'team':request.user.role in TEAM})

def prescription_rows(value,prefix=''):
    if isinstance(value,dict) and value:
        return [row for key,child in value.items() for row in prescription_rows(child,f'{prefix} / {str(key).replace("_"," ")}'.strip(' /'))]
    if isinstance(value,list) and value:
        return [row for index,child in enumerate(value,1) for row in prescription_rows(child,f'{prefix} / {index}')]
    return [(prefix,'—' if value is None or value=={} or value==[] else str(value))]

@role_page(*ALL)
def prescription_detail(request,pk):
    from .prescription_services import display_context
    query=Prescription.objects.filter(finalized_at__isnull=False).select_related('appointment__customer','recorded_by','form_template')
    if request.user.role=='customer': query=query.filter(appointment__customer=request.user)
    prescription=get_object_or_404(query,pk=pk)
    return render(request,'clinic/customers/prescription.html',{'prescription':prescription,**display_context(prescription),'team':request.user.role in TEAM})
