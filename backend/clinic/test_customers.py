from datetime import datetime,time,timedelta
from decimal import Decimal
from unittest.mock import patch
from django.db import IntegrityError
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from .models import User, CustomerRecord, AuditEvent, Order, Product, Appointment, Prescription
from . import services,customer_services

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CustomerTests(TestCase):
    def setUp(self):
        self.staff=User.objects.create_user(username='staff@example.com',email='staff@example.com',role='staff')
        self.owner=User.objects.create_user(username='owner@example.com',email='owner@example.com',role='owner')
        self.customer=User.objects.create_user(username='alex@example.com',email='alex@example.com',first_name='Alex',last_name='Rivera',phone='09123456789',role='customer',password='TestPassword123!')
        self.other=User.objects.create_user(username='other@example.com',email='other@example.com',first_name='Other',last_name='Person',role='customer')
        self.record=CustomerRecord.objects.create(user=self.customer,notes='PRIVATE-CLINIC')
        CustomerRecord.objects.create(user=self.other)
        self.client.force_login(self.staff)
        self.data={'first_name':'New','last_name':'Customer','email':'NEW@example.com','phone':'09111222333','notes':'PRIVATE-NEW'}

    def test_search_status_pagination_and_empty(self):
        url=reverse('customer-list')
        for q in ['Alex Rivera','alex@example.com','09123456789']:
            response=self.client.get(url,{'q':q});self.assertContains(response,'Alex Rivera');self.assertNotContains(response,'Other Person')
        customer_services.update_customer(actor=self.staff,customer_id=self.other.pk,data={'is_active':False})
        self.assertContains(self.client.get(url,{'status':'inactive'}),'Other Person')
        self.assertNotContains(self.client.get(url,{'status':'inactive'}),'Alex Rivera')
        User.objects.bulk_create([User(username=f'p{i}@example.com',email=f'p{i}@example.com',role='customer') for i in range(22)])
        self.assertEqual(len(self.client.get(url,{'page':2}).context['page']),4)
        self.assertContains(self.client.get(url,{'q':'nomatch'}),'No customers found')
        self.client.force_login(self.owner);self.assertEqual(self.client.get(url).status_code,200)

    def test_create_duplicate_validation_and_allowlist(self):
        url=reverse('customer-create')
        response=self.client.post(url,dict(self.data,role='owner',is_superuser=True,password='forged'))
        user=User.objects.get(email='new@example.com')
        self.assertRedirects(response,reverse('customer-detail',args=[user.pk]))
        self.assertEqual(user.role,'customer');self.assertFalse(user.is_superuser);self.assertFalse(user.check_password('forged'))
        self.assertEqual(user.customer_record.notes,'PRIVATE-NEW')
        self.assertEqual(self.client.post(url,self.data).status_code,200)
        self.assertEqual(User.objects.filter(email='new@example.com').count(),1)
        self.assertEqual(self.client.post(url,dict(self.data,email='invalid@example.com',phone='bad')).status_code,200)
        self.assertFalse(User.objects.filter(email='invalid@example.com').exists())
        with patch('clinic.customer_services.User.save',side_effect=IntegrityError('duplicate')):
            self.assertContains(self.client.post(url,dict(self.data,email='race@example.com')),'already exists')

    def test_team_edit_validation_and_audit(self):
        url=reverse('customer-edit',args=[self.customer.pk])
        data={'first_name':'Changed','last_name':'Rivera','phone':'bad','notes':'new note'}
        self.client.post(url,data);self.customer.refresh_from_db();self.record.refresh_from_db()
        self.assertEqual(self.customer.first_name,'Alex');self.assertEqual(self.record.notes,'PRIVATE-CLINIC')
        data['phone']='09999999999'
        self.assertEqual(self.client.post(url,data).status_code,302)
        event=AuditEvent.objects.get(action='customer_record_updated')
        self.assertEqual(set(event.changed_fields),{'first_name','phone','notes'});self.assertEqual(event.actor,self.staff)
        self.assertNotIn('new note',str(event.changed_fields))
        self.assertContains(self.client.get(reverse('customer-detail',args=[self.customer.pk]),{'tab':'activity'}),'Customer record updated')
        self.client.post(url,data);self.assertEqual(AuditEvent.objects.filter(action='customer_record_updated').count(),1)

    def test_self_update_and_private_notes_are_scoped(self):
        self.client.force_login(self.customer)
        response=self.client.post(reverse('my-profile-edit'),{'first_name':'Updated','last_name':'Rivera','phone':'','role':'owner','email':'bad@example.com','notes':'forged','is_active':False})
        self.assertRedirects(response,reverse('my-profile'))
        self.customer.refresh_from_db();self.record.refresh_from_db()
        self.assertEqual(self.customer.first_name,'Updated');self.assertEqual(self.customer.role,'customer');self.assertTrue(self.customer.is_active)
        self.assertEqual(self.customer.email,'alex@example.com');self.assertEqual(self.record.notes,'PRIVATE-CLINIC')
        for tab in ['appointments','prescriptions','orders','payments','activity']:
            response=self.client.get(reverse('my-profile'),{'tab':tab,'customer':self.other.pk})
            self.assertEqual(response.status_code,200);self.assertNotContains(response,'PRIVATE-CLINIC');self.assertNotContains(response,'Record activity')
            self.assertEqual(response.context['customer'].pk,self.customer.pk)

    def test_roles_and_anonymous_routes(self):
        self.client.force_login(self.customer)
        for name,args in [('customer-list',[]),('customer-create',[]),('customer-detail',[self.other.pk]),('customer-edit',[self.customer.pk])]:
            self.assertEqual(self.client.get(reverse(name,args=args)).status_code,403)
        self.assertEqual(self.client.post(reverse('customer-state',args=[self.other.pk]),{'state':'inactive'}).status_code,403)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('my-profile')).status_code,403)
        self.assertEqual(self.client.get(reverse('customer-detail',args=[self.owner.pk])).status_code,404)
        self.client.logout();self.assertRedirects(self.client.get(reverse('customer-list')),reverse('team-login'))
        self.assertRedirects(self.client.get(reverse('my-profile')),reverse('customer-login'))

    def test_deactivation_revokes_old_token_and_session_after_reactivation(self):
        old=Client();old.force_login(self.customer)
        token=Token.objects.create(user=self.customer).key
        url=reverse('customer-state',args=[self.customer.pk])
        self.client.post(url,{'state':'inactive'})
        self.customer.refresh_from_db();self.assertFalse(self.customer.is_active);self.assertEqual(self.customer.session_version,1)
        self.assertFalse(Token.objects.filter(user=self.customer).exists())
        self.assertFalse(Client().login(email=self.customer.email,password='TestPassword123!'))
        self.client.post(url,{'state':'active'})
        self.assertRedirects(old.get(reverse('my-profile')),reverse('customer-login'))
        api=APIClient();api.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        self.assertEqual(api.get('/api/auth/me/').status_code,401)
        self.assertTrue(old.login(email=self.customer.email,password='TestPassword123!'))
        self.assertEqual(old.get(reverse('my-profile')).status_code,200)
        self.assertTrue(CustomerRecord.objects.filter(pk=self.record.pk).exists())

    def test_post_csrf_and_invalid_state(self):
        url=reverse('customer-state',args=[self.customer.pk])
        self.assertEqual(self.client.get(url).status_code,405)
        self.client.post(url,{'state':'bad'});self.customer.refresh_from_db();self.assertTrue(self.customer.is_active)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.staff)
        self.assertEqual(csrf.post(url,{'state':'inactive'}).status_code,403)
        self.assertEqual(csrf.post(reverse('customer-create'),self.data).status_code,403)

    def test_order_totals_payments_and_ownership(self):
        p=Product.objects.create(sku='TEST',name='Test Frame',category='frame',price=Decimal('999.00'),stock_quantity=3)
        order=services.create_order(customer=self.customer,item_data=[{'product_id':p.pk,'quantity':2}],actor=self.staff)
        services.record_payment(order_id=order.pk,amount='500.00',method='cash',cash_tendered='1000.00',actor=self.staff)
        services.record_payment(order_id=order.pk,amount='750.00',method='gcash',gcash_reference='TEST-REF',actor=self.staff)
        other=Order.objects.create(customer=self.other,created_by=self.staff,total=9000)
        p.price=2000;p.save()
        self.client.force_login(self.customer)
        response=self.client.get(reverse('my-profile'),{'tab':'orders'})
        self.assertEqual(response.context['total'],Decimal('1998.00'));self.assertEqual(response.context['paid'],Decimal('1250.00'));self.assertEqual(response.context['balance'],Decimal('748.00'))
        response=self.client.get(reverse('account-order-detail',args=[order.pk]))
        self.assertContains(response,'₱999.00');self.assertContains(response,'₱748.00');self.assertContains(response,'TEST-REF')
        self.assertEqual(self.client.get(reverse('account-order-detail',args=[other.pk])).status_code,404)
        self.assertContains(self.client.get(reverse('my-profile'),{'tab':'payments'}),'GCash')
        self.client.force_login(self.staff);self.assertEqual(self.client.get(reverse('account-order-detail',args=[other.pk])).status_code,200)

    def test_finalized_prescription_scope_and_escaping(self):
        start=timezone.make_aware(datetime.combine(timezone.localdate()+timedelta(days=3),time(10)))
        ids=[]
        for customer,finalized in [(self.customer,True),(self.customer,False),(self.other,True)]:
            appt=Appointment.objects.create(customer=customer,service='eye_exam',resource='optometrist',starts_at=start,ends_at=start+timedelta(hours=1),status='completed',created_by=self.staff)
            rx=Prescription.objects.create(appointment=appt,recorded_by=self.owner,details={'eye':{'test':'<script>unsafe</script>'}},finalized_at=timezone.now() if finalized else None);ids.append(rx.pk)
        self.client.force_login(self.customer)
        self.assertContains(self.client.get(reverse('account-prescription-detail',args=[ids[0]])),'&lt;script&gt;unsafe&lt;/script&gt;')
        for pk in ids[1:]: self.assertEqual(self.client.get(reverse('account-prescription-detail',args=[pk])).status_code,404)
        response=self.client.get(reverse('my-profile'),{'tab':'prescriptions'})
        self.assertNotContains(response,reverse('account-prescription-detail',args=[ids[1]]))
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('account-prescription-detail',args=[ids[0]])).status_code,200)
        self.assertEqual(self.client.get(reverse('account-prescription-detail',args=[ids[1]])).status_code,404)

    def test_api_shares_validation_audit_and_protected_fields(self):
        api=APIClient();api.force_authenticate(user=self.staff)
        response=api.post('/api/customers/',dict(self.data,role='owner'),format='json')
        self.assertEqual(response.status_code,201,response.data)
        self.assertEqual(User.objects.get(email='new@example.com').role,'customer')
        self.assertEqual(api.patch(f'/api/customers/{self.owner.pk}/',{'is_active':False},format='json').status_code,404)
        self.assertEqual(api.patch(f'/api/customers/{self.customer.pk}/',{'first_name':'Fail','phone':'bad'},format='json').status_code,400)
        self.customer.refresh_from_db();self.assertEqual(self.customer.first_name,'Alex')
        api.patch(f'/api/customers/{self.customer.pk}/',{'is_active':False},format='json')
        self.customer.refresh_from_db();self.assertEqual(self.customer.session_version,1)
        api.patch(f'/api/customers/{self.customer.pk}/',{'is_active':True},format='json')
        self.customer.refresh_from_db();api.force_authenticate(user=self.customer)
        self.assertEqual(api.get('/api/customers/').status_code,403)
        self.assertEqual(api.patch('/api/auth/me/',{'phone':'09999999999','notes':'forged','role':'owner'},format='json').status_code,200)
        self.record.refresh_from_db();self.assertEqual(self.record.notes,'PRIVATE-CLINIC')
        self.assertTrue(AuditEvent.objects.filter(action='customer_profile_updated').exists())

    def test_missing_record_and_staff_session_revocation(self):
        CustomerRecord.objects.filter(user=self.other).delete()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('my-profile')).status_code,200)
        self.client.post(reverse('my-profile-edit'),{'first_name':'Other','last_name':'Updated','phone':''})
        self.assertTrue(CustomerRecord.objects.filter(user=self.other).exists())
        old=Client();old.force_login(self.staff)
        api=APIClient();api.force_authenticate(user=self.owner)
        for active in [False,True]: api.patch(f'/api/staff/{self.staff.pk}/',{'is_active':active},format='json')
        self.assertRedirects(old.get(reverse('customer-list')),reverse('team-login'))
