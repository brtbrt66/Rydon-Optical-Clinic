from datetime import datetime,time,timedelta
from decimal import Decimal
from django.test import TestCase,Client,override_settings
from django.urls import reverse
from django.utils import timezone
from .models import User,Product,Favorite,ClinicContent,Order,Appointment
from . import services

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ContentReportsTests(TestCase):
    def setUp(self):
        self.owner=User.objects.create_user(username='owner@example.com',email='owner@example.com',role='owner')
        self.staff=User.objects.create_user(username='staff@example.com',email='staff@example.com',role='staff')
        self.customer=User.objects.create_user(username='one@example.com',email='one@example.com',role='customer')
        self.other=User.objects.create_user(username='two@example.com',email='two@example.com',role='customer')
        self.product=Product.objects.create(sku='FAV',name='Golden Test Frame',category='frame',price=1000,stock_quantity=4,reorder_minimum=2,target_stock=8)
    def test_favorite_ownership_idempotency_and_hidden_products(self):
        self.client.force_login(self.customer);url=reverse('favorite-action',args=[self.product.pk])
        self.client.post(url,{'action':'add'});self.client.post(url,{'action':'add'})
        self.assertEqual(Favorite.objects.count(),1)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse('customer-favorites')),'Golden Test Frame')
        self.client.post(url,{'action':'remove','customer':self.customer.pk});self.assertEqual(Favorite.objects.count(),1)
        self.client.force_login(self.customer);self.product.published=False;self.product.save()
        self.assertContains(self.client.get(reverse('customer-favorites')),'Saved frame unavailable')
        self.assertEqual(self.client.post(url,{'action':'add'}).status_code,404)
        self.client.post(url,{'action':'remove'});self.assertEqual(Favorite.objects.count(),0)
    def test_preferences_attach_without_stock_reservation_and_team_visibility(self):
        self.client.force_login(self.customer)
        day=timezone.localdate()+timedelta(days=3)
        response=self.client.post(reverse('appointment-book'),{'service':'eye_exam','date':str(day),'time':'10:00','preferred_products':[self.product.pk]})
        self.assertEqual(response.status_code,302)
        appointment=Appointment.objects.get();self.assertEqual(list(appointment.preferred_products.all()),[self.product])
        self.product.refresh_from_db();self.assertEqual(self.product.stock_quantity,4)
        self.client.force_login(self.staff);self.assertContains(self.client.get(reverse('appointment-detail',args=[appointment.pk])),'Golden Test Frame')
        self.client.force_login(self.other);self.assertEqual(self.client.get(reverse('appointment-detail',args=[appointment.pk])).status_code,404)
    def test_favorite_requires_post_csrf_and_customer(self):
        self.client.force_login(self.customer);url=reverse('favorite-action',args=[self.product.pk])
        self.assertEqual(self.client.get(url).status_code,405)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.customer);self.assertEqual(csrf.post(url,{'action':'add'}).status_code,403)
        self.client.force_login(self.staff);self.assertEqual(self.client.post(url,{'action':'add'}).status_code,403)
    def test_content_owner_approval_drafts_and_escaping(self):
        self.client.force_login(self.owner)
        data={'title':'Clinic guide','slug':'clinic-guide','kind':'guide','body':'<script>unsafe</script>','display_order':0,'published':'on'}
        response=self.client.post(reverse('content-editor'),data);self.assertContains(response,'Confirm clinic approval')
        self.assertEqual(ClinicContent.objects.count(),0)
        data['confirmed']='on';self.assertEqual(self.client.post(reverse('content-editor'),data).status_code,302)
        self.assertContains(Client().get(reverse('help-article',args=['clinic-guide'])),'&lt;script&gt;unsafe&lt;/script&gt;')
        obj=ClinicContent.objects.get();obj.published=False;obj.save()
        self.assertEqual(Client().get(reverse('help-article',args=['clinic-guide'])).status_code,404)
        self.client.force_login(self.staff);self.assertEqual(self.client.get(reverse('content-editor')).status_code,403)
    def test_report_reconciliation_dates_and_export(self):
        order=services.create_order(customer=self.customer,item_data=[{'product_id':self.product.pk,'quantity':2}],actor=self.staff)
        services.record_payment(order_id=order.pk,amount='500.00',method='cash',cash_tendered='1000.00',actor=self.staff)
        self.client.force_login(self.owner)
        today=timezone.localdate();params={'start':str(today),'end':str(today)}
        response=self.client.get(reverse('clinic-reports'),params)
        self.assertEqual(response.status_code,200)
        result=response.context['result'];self.assertEqual(result['ordered'],Decimal('2000.00'));self.assertEqual(result['received'],Decimal('500.00'));self.assertEqual(result['balance'],Decimal('1500.00'))
        self.assertEqual(result['daily'][0]['amount'],Decimal('500.00'));self.assertEqual(result['top'][0]['units'],2)
        self.assertEqual(result['low_stock'][0]['suggested'],6)
        exported=self.client.get(reverse('clinic-reports'),dict(params,export='csv'));self.assertEqual(exported.status_code,200);self.assertIn('500.00',exported.content.decode());self.assertNotIn(self.customer.email,exported.content.decode())
        self.client.force_login(self.staff);self.assertEqual(self.client.get(reverse('clinic-reports'),params).status_code,403)
        self.client.force_login(self.customer);self.assertEqual(self.client.get(reverse('clinic-reports'),params).status_code,403)
    def test_reports_empty_invalid_and_zero_days(self):
        self.client.force_login(self.owner);today=timezone.localdate()
        response=self.client.get(reverse('clinic-reports'),{'start':str(today-timedelta(days=2)),'end':str(today)})
        self.assertEqual(len(response.context['result']['daily']),3);self.assertEqual(response.context['result']['received'],0)
        response=self.client.get(reverse('clinic-reports'),{'start':str(today),'end':str(today-timedelta(days=1))})
        self.assertIsNone(response.context['result']);self.assertContains(response,'End date must')
