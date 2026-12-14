import uuid
from decimal import Decimal
from datetime import datetime,time,timedelta
from django.test import TestCase,Client,override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from .models import User,Product,Order,Payment,StockMovement,Prescription,Appointment
from . import services

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PosTests(TestCase):
    def setUp(self):
        self.staff=User.objects.create_user(username='staff@example.com',email='staff@example.com',role='staff')
        self.owner=User.objects.create_user(username='owner@example.com',email='owner@example.com',role='owner')
        self.customer=User.objects.create_user(username='one@example.com',email='one@example.com',role='customer',first_name='Alex')
        self.other=User.objects.create_user(username='two@example.com',email='two@example.com',role='customer')
        self.product=Product.objects.create(sku='POS-TEST',name='Test frame',category='frame',price=Decimal('1200.00'),stock_quantity=5)
        self.client.force_login(self.staff)
    def sale_data(self):
        return {'customer':self.customer.pk,'submission_key':str(uuid.uuid4()),'items-TOTAL_FORMS':2,'items-INITIAL_FORMS':0,'items-MIN_NUM_FORMS':1,'items-MAX_NUM_FORMS':30,'items-0-product':self.product.pk,'items-0-quantity':2,'items-1-product':'','items-1-quantity':1,'action':'review'}
    def order(self):return services.create_order(customer=self.customer,item_data=[{'product_id':self.product.pk,'quantity':2}],actor=self.staff,submission_key=uuid.uuid4())
    def test_review_confirm_replay_and_stock_once(self):
        response=self.client.post(reverse('pos-new'),self.sale_data());self.assertEqual(response.status_code,200)
        self.assertTemplateUsed(response,'clinic/pos/confirm.html');self.assertEqual(Order.objects.count(),0)
        quote=response.context['quote']
        first=self.client.post(reverse('pos-confirm'),{'quote':quote});self.assertEqual(first.status_code,302)
        again=self.client.post(reverse('pos-confirm'),{'quote':quote});self.assertEqual(first.url,again.url)
        self.assertEqual(Order.objects.count(),1);self.assertEqual(StockMovement.objects.filter(reason='sale').count(),1)
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,3)
        self.assertEqual(self.client.get(first.url).status_code,200)
    def test_confirm_price_change_and_signature_tampering(self):
        response=self.client.post(reverse('pos-new'),self.sale_data());quote=response.context['quote']
        self.product.price=1500;self.product.save()
        self.client.post(reverse('pos-confirm'),{'quote':quote});self.assertEqual(Order.objects.count(),0)
        self.client.post(reverse('pos-confirm'),{'quote':quote+'bad'});self.assertEqual(Order.objects.count(),0)
    def test_payments_partial_cash_gcash_replay_and_receipt_scope(self):
        order=self.order();url=reverse('pos-order',args=[order.pk]);key=uuid.uuid4()
        cash={'method':'cash','amount':'1000.00','cash_tendered':'1500.00','submission_key':str(key)}
        self.assertEqual(self.client.post(url,cash).status_code,302);self.client.post(url,cash)
        self.assertEqual(Payment.objects.count(),1);self.assertEqual(Payment.objects.get().change,Decimal('500.00'))
        self.client.post(url,{'method':'gcash','amount':'1400.00','gcash_reference':'DEMO-POS-REF','submission_key':str(uuid.uuid4())})
        self.assertEqual(Payment.objects.count(),2);order.refresh_from_db();self.assertEqual(order.balance,0)
        payment=Payment.objects.last();self.client.force_login(self.customer)
        self.assertContains(self.client.get(reverse('payment-record',args=[payment.pk])),'DEMO-POS-REF')
        self.client.force_login(self.other);self.assertEqual(self.client.get(reverse('payment-record',args=[payment.pk])).status_code,404)
    def test_overpayment_wrong_fields_and_duplicate_reference(self):
        order=self.order();url=reverse('pos-order',args=[order.pk])
        for data in [{'method':'cash','amount':'2500','cash_tendered':'2500'},{'method':'cash','amount':'1000','cash_tendered':'1'},{'method':'gcash','amount':'1000','gcash_reference':''}]:
            self.assertEqual(self.client.post(url,dict(data,submission_key=str(uuid.uuid4()))).status_code,200)
        self.assertEqual(Payment.objects.count(),0)
        services.record_payment(order_id=order.pk,amount='100',method='gcash',gcash_reference='REF-ONE',actor=self.staff)
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):services.record_payment(order_id=order.pk,amount='100',method='gcash',gcash_reference='ref-one',actor=self.staff)
    def test_customer_denied_pos_and_csrf(self):
        order=self.order();self.client.force_login(self.customer)
        for name,args in [('pos-list',[]),('pos-new',[]),('pos-order',[order.pk]),('pos-customer-prescriptions',[])]:
            self.assertEqual(self.client.get(reverse(name,args=args)).status_code,403)
        self.assertEqual(self.client.post(reverse('pos-confirm'),{'quote':'x'}).status_code,403)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.staff)
        self.assertEqual(csrf.post(reverse('pos-new'),self.sale_data()).status_code,403)
    def test_status_transitions_and_full_payment_before_release(self):
        order=self.order();url=reverse('pos-order-status',args=[order.pk])
        self.client.post(url,{'status':'released'});order.refresh_from_db();self.assertEqual(order.status,'ordered')
        for status in ['preparing','ready']:self.client.post(url,{'status':status})
        self.client.post(url,{'status':'released'});order.refresh_from_db();self.assertEqual(order.status,'ready')
        services.record_payment(order_id=order.pk,amount=order.total,method='cash',cash_tendered=order.total,actor=self.staff)
        self.client.post(url,{'status':'released'});order.refresh_from_db();self.assertEqual(order.status,'released')
        self.assertEqual(self.client.get(url).status_code,405)
    def test_duplicate_product_and_insufficient_stock_atomic(self):
        data=self.sale_data();data.update({'items-1-product':self.product.pk,'items-1-quantity':1})
        response=self.client.post(reverse('pos-new'),data);self.assertContains(response,'List each product once')
        data=self.sale_data();data['items-0-quantity']=6
        response=self.client.post(reverse('pos-new'),data);self.client.post(reverse('pos-confirm'),{'quote':response.context['quote']})
        self.assertEqual(Order.objects.count(),0);self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,5)
    def test_order_links_exact_finalized_customer_prescription(self):
        start=timezone.make_aware(datetime.combine(timezone.localdate()-timedelta(days=1),time(10)))
        exam=Appointment.objects.create(customer=self.customer,service='eye_exam',status='completed',resource='optometrist',starts_at=start,ends_at=start+timedelta(hours=1),created_by=self.staff)
        rx=Prescription.objects.create(appointment=exam,recorded_by=self.owner,details={'test':'Synthetic'},finalized_at=timezone.now())
        lens=Product.objects.create(sku='POS-LENS',name='Lens',category='prescription_lens',price=1000)
        order=services.create_order(customer=self.customer,item_data=[{'product_id':lens.pk,'quantity':1}],actor=self.staff,prescription_id=rx.pk)
        self.assertEqual(order.prescription_id,rx.pk)
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):services.create_order(customer=self.other,item_data=[{'product_id':lens.pk,'quantity':1}],actor=self.staff,prescription_id=rx.pk)
        response=self.client.get(reverse('pos-customer-prescriptions'),{'customer':self.customer.pk})
        self.assertEqual(response.json()['prescriptions'][0]['id'],rx.pk);self.assertNotContains(response,'Synthetic')
    def test_api_idempotency_and_key_reuse_is_rejected(self):
        api=APIClient();api.force_authenticate(user=self.staff);key=str(uuid.uuid4())
        data={'customer':self.customer.pk,'items':[{'product':self.product.pk,'quantity':1}],'submission_key':key}
        first=api.post('/api/orders/',data,format='json');self.assertEqual(first.status_code,201,first.data)
        second=api.post('/api/orders/',data,format='json');self.assertEqual(first.data['id'],second.data['id'])
        data['items'][0]['quantity']=2
        self.assertEqual(api.post('/api/orders/',data,format='json').status_code,400)
        self.assertEqual(Order.objects.count(),1)
