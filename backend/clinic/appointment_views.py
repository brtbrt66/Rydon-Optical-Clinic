import secrets
from datetime import date
from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework.exceptions import ValidationError
from . import services, customer_services
from .appointment_forms import AppointmentFilter, BookingForm, CancelForm, WalkInForm
from .models import Appointment, AppointmentChange, CustomerRecord, User
from .web_views import role_page

TEAM = [User.Role.STAFF, User.Role.OWNER]
ALL = [User.Role.CUSTOMER, *TEAM]


def is_team(user):
    return user.role in TEAM


def permitted_appointment(request, pk):
    query = Appointment.objects.select_related('customer').prefetch_related('changes__reviewed_by')
    if not is_team(request.user):
        query = query.filter(customer=request.user)
    return get_object_or_404(query, pk=pk)


def errors(detail):
    if isinstance(detail, dict):
        return ' '.join(errors(value) for value in detail.values())
    if isinstance(detail, (list, tuple)):
        return ' '.join(errors(value) for value in detail)
    return str(detail)


@role_page(*ALL)
def appointment_list(request):
    team = is_team(request.user)
    query = Appointment.objects.select_related('customer').order_by('-starts_at','-pk')
    if not team:
        query = query.filter(customer=request.user)
    filters = AppointmentFilter(request.GET)
    if not team:
        filters.fields.pop('q')
    if filters.is_valid():
        data = filters.cleaned_data
        if data.get('date'):
            begin, end = services.day_bounds(data['date'])
            query = query.filter(starts_at__gte=begin, starts_at__lt=end)
        if data.get('status'):
            query = query.filter(status=data['status'])
        if team and data.get('q'):
            value = data['q']
            query = query.filter(Q(customer__first_name__icontains=value)|Q(customer__last_name__icontains=value)|Q(customer__email__icontains=value))
    else:
        query = query.none()
    reviews = AppointmentChange.objects.filter(status='pending',appointment__status__in=['pending','confirmed']).select_related('appointment__customer').order_by('created_at') if team else []
    params=request.GET.copy();params.pop('page',None)
    return render(request,'clinic/appointments/list.html',{'team':team,'filters':filters,'page':Paginator(query,20).get_page(request.GET.get('page')),'reviews':reviews,'filter_query':params.urlencode()})


@role_page(*ALL)
def availability(request):
    try:
        day = date.fromisoformat(request.GET.get('date',''))
        service = request.GET.get('service','')
        appointment = permitted_appointment(request, request.GET['appointment']) if request.GET.get('appointment','').isdigit() else None
        if appointment:
            service=appointment.service
        customer=appointment.customer if appointment else (request.user if not is_team(request.user) else None)
        if is_team(request.user) and not appointment and request.GET.get('customer','').isdigit():
            customer=get_object_or_404(User,pk=request.GET['customer'],role='customer',is_active=True)
        slots=services.available_slots(day,service,customer=customer,exclude_id=appointment.pk if appointment else None)
    except (ValueError,ValidationError):
        return JsonResponse({'error':'Select a valid service and date.'},status=400)
    return JsonResponse({'slots':[{'value':slot.strftime('%H:%M'),'label':slot.strftime('%I:%M %p').lstrip('0')} for slot in slots]})


@role_page(*ALL)
def book(request, walk_in=False):
    if walk_in and not is_team(request.user):
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden('Only the clinic team can record walk-ins.')
    if not walk_in and is_team(request.user):
        return redirect('appointment-walk-in')
    form_class=WalkInForm if walk_in else BookingForm
    refresh=request.method=='POST' and request.POST.get('action')=='load'
    initial=request.POST.dict() if refresh else request.GET.dict()
    if request.method=='GET' and request.GET.get('preferred_product','').isdigit():
        initial['preferred_products']=[request.GET['preferred_product']]
    elif refresh:
        initial['preferred_products']=request.POST.getlist('preferred_products')
    selected_customer = request.user if not walk_in else None
    if walk_in:
        selected_id = (request.POST if request.method == 'POST' else request.GET).get('customer', '')
        if selected_id.isdigit():
            selected_customer = User.objects.filter(pk=selected_id, role='customer', is_active=True).first()
    form=form_class(request.POST if request.method=='POST' and not refresh else None,initial=initial,customer=selected_customer)
    if request.method=='POST' and not refresh and form.is_valid():
        try:
            with transaction.atomic():
                data=form.cleaned_data
                customer=data.get('customer') if walk_in else request.user
                if customer is None:
                    customer=customer_services.create_customer(actor=request.user, data={key:data.get(key, '') for key in ['email','first_name','last_name','phone']}).user
                appointment=services.create_appointment(customer=customer,service=data['service'],start=form.start,actor=request.user,source='walk_in' if walk_in else 'online',note=data.get('note',''),preferred_product_ids=[p.pk for p in data.get('preferred_products',[])])
        except ValidationError as exc:
            form.add_error(None,errors(exc.detail))
        except IntegrityError:
            form.add_error(None,'This customer email was just registered. Select the existing customer and try again.')
        else:
            messages.success(request,'Appointment saved. It is pending clinic confirmation.')
            return redirect('appointment-detail',pk=appointment.pk)
    return render(request,'clinic/appointments/book.html',{'form':form,'walk_in':walk_in,'duration':settings.RYDON_SLOT_MINUTES,'title':'Record a walk-in' if walk_in else 'Book an appointment'})


@role_page(*ALL)
def detail(request,pk):
    appointment=permitted_appointment(request,pk)
    pending=appointment.changes.filter(status='pending').exists()
    actions={'pending':[('confirmed','Confirm booking'),('cancelled','Cancel appointment')],'confirmed':[('checked_in','Check in'),('cancelled','Cancel appointment')],'checked_in':[('completed','Mark completed')]}
    return render(request,'clinic/appointments/detail.html',{'appointment':appointment,'team':is_team(request.user),'can_request':appointment.status in ['pending','confirmed'] and appointment.starts_at>timezone.now() and not pending,'pending':pending,'actions':actions.get(appointment.status,[])})


@role_page(*ALL)
def change_request(request,pk,kind):
    appointment=permitted_appointment(request,pk)
    refresh=request.method=='POST' and request.POST.get('action')=='load'
    initial=request.POST.dict() if refresh else {'service':appointment.service,'date':timezone.localtime(appointment.starts_at).date().isoformat()}
    form=(BookingForm(request.POST if request.method=='POST' and not refresh else None,initial=initial,customer=appointment.customer,appointment=appointment) if kind=='reschedule' else CancelForm(request.POST if request.method=='POST' else None))
    if kind=='reschedule':
        form.fields['note'].label='Reason (optional)'
    if request.method=='POST' and not refresh and form.is_valid():
        try:
            services.request_appointment_change(appointment,kind=kind,actor=request.user,proposed_start=form.start if kind=='reschedule' else None,reason=form.cleaned_data.get('note',form.cleaned_data.get('reason','')))
        except ValidationError as exc:
            form.add_error(None,errors(exc.detail))
        else:
            messages.success(request,'Your request was sent to the clinic. Your original appointment stays reserved until the team approves the change.')
            return redirect('appointment-detail',pk=pk)
    return render(request,'clinic/appointments/book.html',{'form':form,'appointment':appointment,'kind':kind,'duration':settings.RYDON_SLOT_MINUTES,'title':'Request reschedule' if kind=='reschedule' else 'Request cancellation'})


@role_page(*TEAM)
@require_POST
def status_update(request,pk):
    get_object_or_404(Appointment,pk=pk)
    try:
        services.set_appointment_status(pk,request.POST.get('status',''),request.user)
    except ValidationError as exc:
        messages.error(request,errors(exc.detail))
    else:
        messages.success(request,'Appointment status updated.')
    return redirect('appointment-detail',pk=pk)


@role_page(*TEAM)
@require_POST
def review(request,pk):
    change=get_object_or_404(AppointmentChange,pk=pk)
    decision=request.POST.get('decision')
    if decision not in ['approve','reject']:
        messages.error(request,'Choose approve or reject.')
    else:
        try:
            services.review_appointment_change(pk,approve=decision=='approve',actor=request.user)
        except ValidationError as exc:
            messages.error(request,errors(exc.detail))
        else:
            messages.success(request,'Change request approved.' if decision=='approve' else 'Change request declined; the original appointment is unchanged.')
    return redirect('appointment-detail',pk=change.appointment_id)
