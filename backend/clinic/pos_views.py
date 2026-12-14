import uuid
from decimal import Decimal
from django.contrib import messages
from django.core import signing
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404,redirect,render
from django.views.decorators.http import require_POST
from rest_framework.exceptions import ValidationError
from .models import User,Order,Payment,Prescription
from .web_views import role_page
from .catalog_views import page_context
from .customer_views import errors
from .pos_forms import SaleForm,ItemFormSet,PaymentForm
from . import services

TEAM=('owner','staff')

def context(request,**values):return page_context(request,workspace='sales',**values)

@role_page(*TEAM)
def sales(request):
    query=Order.objects.select_related('customer').prefetch_related('payments').order_by('-created_at','-pk')
    q=request.GET.get('q','')[:150];status=request.GET.get('status','')
    if q:
        match=Q(customer__first_name__icontains=q)|Q(customer__last_name__icontains=q)|Q(customer__email__icontains=q)
        if q.isdigit():match|=Q(pk=int(q))
        query=query.filter(match)
    if status in Order.Status.values:query=query.filter(status=status)
    params=request.GET.copy();params.pop('page',None)
    return render(request,'clinic/pos/list.html',context(request,page=Paginator(query,20).get_page(request.GET.get('page')),q=q,status=status,statuses=Order.Status.choices,filter_query=params.urlencode()))

@role_page(*TEAM)
def new_sale(request):
    customer_id=(request.POST if request.method=='POST' else request.GET).get('customer','')
    customer=User.objects.filter(pk=customer_id,role='customer',is_active=True).first() if str(customer_id).isdigit() else None
    form=SaleForm(request.POST if request.method=='POST' else None,customer=customer,initial={'submission_key':uuid.uuid4(),'customer':customer})
    items=ItemFormSet(request.POST if request.method=='POST' else None,prefix='items')
    if request.method=='POST' and request.POST.get('action')!='load':
        valid=form.is_valid();valid_items=items.is_valid()
        if valid and valid_items:
            rows=[];total=Decimal('0.00')
            for row in items:
                if not row.cleaned_data or row.cleaned_data.get('DELETE'):continue
                product=row.cleaned_data['product'];quantity=row.cleaned_data['quantity'];line=product.price*quantity
                rows.append({'product':product,'quantity':quantity,'line_total':line});total+=line
            if total>Decimal('9999999999.99'):form.add_error(None,'Sale exceeds the supported total.')
            else:
                prescription=form.cleaned_data['prescription']
                quote={'actor':request.user.pk,'customer':form.cleaned_data['customer'].pk,'prescription':prescription.pk if prescription else None,'items':[{'product_id':row['product'].pk,'quantity':row['quantity']} for row in rows],'total':str(total),'key':str(form.cleaned_data['submission_key'])}
                signed_quote=signing.dumps(quote,salt='rydon.sale.review',compress=True)
                return render(request,'clinic/pos/confirm.html',context(request,customer=form.cleaned_data['customer'],rows=rows,total=total,quote=signed_quote,prescription=prescription))
    return render(request,'clinic/pos/new.html',context(request,form=form,items=items))

@role_page(*TEAM)
@require_POST
def confirm_sale(request):
    try:
        quote=signing.loads(request.POST.get('quote',''),salt='rydon.sale.review',max_age=900)
        if quote['actor']!=request.user.pk:raise ValidationError('This review belongs to another account.')
        customer=get_object_or_404(User,pk=quote['customer'],role='customer',is_active=True)
        order=services.create_order(customer=customer,item_data=quote['items'],actor=request.user,prescription_id=quote['prescription'],submission_key=uuid.UUID(quote['key']),expected_total=quote['total'])
    except (signing.BadSignature,ValueError,KeyError,ValidationError) as exc:
        messages.error(request,'Review expired or invalid. Start a new sale.' if not isinstance(exc,ValidationError) else str(exc.detail))
        return redirect('pos-new')
    messages.success(request,'Sale recorded. Add the payment below; the remaining balance is visible in the customer account.')
    return redirect('pos-order',pk=order.pk)

@role_page(*TEAM)
def order_detail(request,pk):
    order=get_object_or_404(Order.objects.select_related('customer','prescription').prefetch_related('items__product','payments'),pk=pk)
    form=PaymentForm(request.POST if request.method=='POST' else None,initial={'submission_key':uuid.uuid4(),'amount':order.balance,'method':'cash'})
    if request.method=='POST' and form.is_valid():
        try:services.record_payment(order_id=pk,actor=request.user,**form.cleaned_data)
        except ValidationError as exc:errors(form,exc.detail)
        else:
            messages.success(request,'Payment recorded.');return redirect('pos-order',pk=pk)
    actions={'ordered':('preparing','Start preparing'),'preparing':('ready','Mark ready for pickup'),'ready':('released','Release order')}
    rows=list(order.items.all())
    for row in rows:row.line_total=row.quantity*row.unit_price
    return render(request,'clinic/pos/order.html',context(request,order=order,items=rows,payments=order.payments.all(),form=form,action=actions.get(order.status)))

@role_page(*TEAM)
@require_POST
def order_status(request,pk):
    get_object_or_404(Order,pk=pk)
    try:services.set_order_status(pk,request.POST.get('status',''),request.user)
    except ValidationError as exc:messages.error(request,str(exc.detail))
    else:messages.success(request,'Order status updated.')
    return redirect('pos-order',pk=pk)

@role_page(*TEAM)
def customer_prescriptions(request):
    value=request.GET.get('customer','')
    if not value.isdigit():return JsonResponse({'prescriptions':[]})
    query=Prescription.objects.filter(appointment__customer_id=value,finalized_at__isnull=False).select_related('appointment')
    return JsonResponse({'prescriptions':[{'id':rx.pk,'label':f'Prescription #{rx.pk} · Eye exam {rx.appointment.starts_at:%Y-%m-%d}'} for rx in query]})

@role_page('owner','staff','customer')
def payment_record(request,pk):
    query=Payment.objects.select_related('order__customer','recorded_by')
    if request.user.role=='customer':query=query.filter(order__customer=request.user)
    payment=get_object_or_404(query,pk=pk)
    return render(request,'clinic/pos/record.html',{'payment':payment})
