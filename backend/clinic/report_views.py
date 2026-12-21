from collections import defaultdict
from datetime import datetime,time,timedelta
from decimal import Decimal
import csv
from django import forms
from django.http import HttpResponse
from django.db.models import Sum,Count,F,DecimalField,ExpressionWrapper
from django.shortcuts import render
from django.utils import timezone
from .models import Order,Payment,OrderItem,Appointment,Product,Prescription,AuditEvent
from .web_views import role_page
from .catalog_views import page_context

class ReportFilter(forms.Form):
    start=forms.DateField(widget=forms.DateInput(attrs={'type':'date'}))
    end=forms.DateField(widget=forms.DateInput(attrs={'type':'date'}))
    def clean(self):
        data=super().clean()
        if data.get('start') and data.get('end'):
            if data['end']<data['start']:self.add_error('end','End date must be on or after start date.')
            elif (data['end']-data['start']).days>730:self.add_error('end','Select a range of up to two years.')
        return data

def report_data(start,end):
    begin=timezone.make_aware(datetime.combine(start,time.min));finish=timezone.make_aware(datetime.combine(end+timedelta(days=1),time.min))
    orders=Order.objects.filter(created_at__gte=begin,created_at__lt=finish)
    payments=Payment.objects.filter(created_at__gte=begin,created_at__lt=finish)
    total_ordered=orders.aggregate(value=Sum('total'))['value'] or Decimal('0.00')
    received=payments.aggregate(value=Sum('amount'))['value'] or Decimal('0.00')
    paid_on_orders=Payment.objects.filter(order__in=orders).aggregate(value=Sum('amount'))['value'] or Decimal('0.00')
    daily=defaultdict(lambda:Decimal('0.00'))
    for payment in payments.only('created_at','amount').iterator(chunk_size=1000):daily[timezone.localtime(payment.created_at).date()]+=payment.amount
    values=[];day=start
    while day<=end:
        values.append({'date':day,'amount':daily[day]});day+=timedelta(days=1)
    maximum=max((row['amount'] for row in values),default=0)
    for row in values:row['width']=float(row['amount']/maximum*100) if maximum else 0
    line=ExpressionWrapper(F('quantity')*F('unit_price'),output_field=DecimalField(max_digits=18,decimal_places=2))
    top=OrderItem.objects.filter(order__in=orders).values('product__sku','product__name').annotate(units=Sum('quantity'),value=Sum(line)).order_by('-units','product__sku')[:10]
    appointments=Appointment.objects.filter(starts_at__gte=begin,starts_at__lt=finish).values('status').annotate(count=Count('pk')).order_by('status')
    recent_start=timezone.now()-timedelta(days=30)
    recent_units=dict(OrderItem.objects.filter(order__created_at__gte=recent_start).values_list('product_id').annotate(units=Sum('quantity')))
    low=[]
    for product in Product.objects.filter(active=True).exclude(category='prescription_lens').filter(stock_quantity__lte=F('reorder_minimum') + F('reserved_quantity')).order_by('sku'):
        low.append({'product':product,'units':recent_units.get(product.pk,0),'suggested':max(0,product.target_stock-product.available_quantity)})
    earliest=Order.objects.order_by('created_at').values_list('created_at',flat=True).first()
    latest=Order.objects.order_by('-created_at').values_list('created_at',flat=True).first()
    return {'order_count':orders.count(),'ordered':total_ordered,'received':received,'balance':total_ordered-paid_on_orders,'daily':values,'top':top,'appointments':appointments,'low_stock':low,'payment_methods':payments.values('method').annotate(amount=Sum('amount')).order_by('method'),'coverage_start':earliest,'coverage_end':latest,'rx_count':Prescription.objects.filter(finalized_at__gte=begin,finalized_at__lt=finish).count()}

@role_page('owner')
def reports(request):
    today=timezone.localdate();data=request.GET if request.GET.get('start') or request.GET.get('end') else {'start':today.replace(day=1),'end':today}
    form=ReportFilter(data);result=None
    if form.is_valid():result=report_data(form.cleaned_data['start'],form.cleaned_data['end'])
    if result and request.GET.get('export')=='csv':
        response=HttpResponse(content_type='text/csv; charset=utf-8');response['Content-Disposition']='attachment; filename="rydon-report.csv"'
        writer=csv.writer(response);writer.writerow(['Rydon Optical Clinic report']);writer.writerow(['Start',str(form.cleaned_data['start']),'End',str(form.cleaned_data['end'])]);writer.writerow(['Order value',str(result['ordered'])]);writer.writerow(['Payments received',str(result['received'])]);writer.writerow(['Outstanding on selected orders, as of export',str(result['balance'])]);writer.writerow(['Date','Payments received'])
        for row in result['daily']:writer.writerow([str(row['date']),str(row['amount'])])
        AuditEvent.objects.create(actor=request.user,action='report_exported',object_type='Report',object_id=0)
        return response
    params=request.GET.copy();params['export']='csv'
    if not params.get('start'):params['start']=str(today.replace(day=1));params['end']=str(today)
    return render(request,'clinic/reports.html',page_context(request,workspace='reports',form=form,result=result,export_query=params.urlencode()))
