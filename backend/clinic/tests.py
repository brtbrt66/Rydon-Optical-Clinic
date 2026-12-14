from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Appointment, CustomerRecord, Order, Product, User


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ClinicWorkflowTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", password="OwnerPass123!", role="owner")
        self.staff = User.objects.create_user(username="staff@example.com", email="staff@example.com", password="StaffPass123!", role="staff")
        self.alex = User.objects.create_user(username="alex@example.com", email="alex@example.com", password="AlexPass123!", role="customer")
        self.other = User.objects.create_user(username="other@example.com", email="other@example.com", password="OtherPass123!", role="customer")
        CustomerRecord.objects.create(user=self.alex)
        CustomerRecord.objects.create(user=self.other)
        self.next_day = timezone.localdate() + timedelta(days=2)
        self.ten = timezone.make_aware(datetime.combine(self.next_day, time(10)))

    def as_user(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.get_or_create(user=user)[0].key}")

    def test_separate_logins_and_staff_privileges(self):
        self.assertEqual(self.client.post("/api/auth/customer/login/", {"email": self.staff.email, "password": "StaffPass123!"}).status_code, 400)
        self.assertEqual(self.client.post("/api/auth/team/login/", {"email": self.alex.email, "password": "AlexPass123!"}).status_code, 400)
        self.assertEqual(self.client.post("/api/auth/team/login/", {"email": self.staff.email, "password": "StaffPass123!"}).status_code, 200)
        self.as_user(self.staff)
        self.assertEqual(self.client.post("/api/staff/", {"email": "new@example.com"}).status_code, 403)
        self.assertEqual(self.client.get("/api/reports/").status_code, 403)
        self.assertEqual(self.client.post("/api/products/", {"sku": "X"}).status_code, 403)
        self.as_user(self.owner)
        result = self.client.post("/api/staff/", {"email": "new@example.com", "first_name": "New", "last_name": "Staff", "password": "LongStaffPass123!"})
        self.assertEqual(result.status_code, 201, result.data)

    def test_appointment_collision_and_approval_keep_original_slot(self):
        self.as_user(self.alex)
        first = self.client.post("/api/appointments/", {"service": "eye_exam", "starts_at": self.ten.isoformat()})
        self.assertEqual(first.status_code, 201, first.data)
        self.as_user(self.other)
        self.assertEqual(self.client.post("/api/appointments/", {"service": "contact_lens", "starts_at": self.ten.isoformat()}).status_code, 400)
        # Frame fitting has a different staff resource and can take the same time.
        self.assertEqual(self.client.post("/api/appointments/", {"service": "frame_fitting", "starts_at": self.ten.isoformat()}).status_code, 201)
        new_time = self.ten + timedelta(hours=2)
        self.as_user(self.alex)
        change = self.client.post(f"/api/appointments/{first.data['id']}/changes/", {"kind": "reschedule", "proposed_start": new_time.isoformat()})
        self.assertEqual(change.status_code, 201, change.data)
        self.as_user(self.other)
        self.assertEqual(self.client.post("/api/appointments/", {"service": "eye_exam", "starts_at": self.ten.isoformat()}).status_code, 400)
        self.as_user(self.staff)
        reviewed = self.client.post(f"/api/appointments/changes/{change.data['id']}/review/", {"approve": True}, format="json")
        self.assertEqual(reviewed.status_code, 200, reviewed.data)
        self.assertEqual(Appointment.objects.get(pk=first.data["id"]).starts_at, new_time)
        # The second customer still has frame fitting at this time. A third
        # customer can use the released optometrist slot.
        third = User.objects.create_user(username="third@example.com", email="third@example.com", role="customer")
        self.as_user(third)
        self.assertEqual(self.client.post("/api/appointments/", {"service": "eye_exam", "starts_at": self.ten.isoformat()}).status_code, 201)

    def test_cancel_request_needs_approval_and_customer_isolation(self):
        self.as_user(self.alex)
        booking = self.client.post("/api/appointments/", {"service": "eye_exam", "starts_at": self.ten.isoformat()})
        self.as_user(self.other)
        self.assertEqual(self.client.get(f"/api/appointments/{booking.data['id']}/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/appointments/{booking.data['id']}/changes/", {"kind": "cancel"}).status_code, 404)
        self.as_user(self.alex)
        change = self.client.post(f"/api/appointments/{booking.data['id']}/changes/", {"kind": "cancel"})
        self.assertEqual(Appointment.objects.get(pk=booking.data["id"]).status, "pending")
        self.as_user(self.staff)
        self.client.post(f"/api/appointments/changes/{change.data['id']}/review/", {"approve": True}, format="json")
        self.assertEqual(Appointment.objects.get(pk=booking.data["id"]).status, "cancelled")

    def test_pos_stock_partial_payments_and_customer_visibility(self):
        self.as_user(self.owner)
        product = self.client.post("/api/products/", {"sku": "FRAME-01", "name": "Frame", "category": "frame", "price": "3500.00", "reorder_minimum": 2, "target_stock": 8})
        self.assertEqual(product.status_code, 201, product.data)
        pk = product.data["id"]
        self.as_user(self.staff)
        self.assertEqual(self.client.post(f"/api/products/{pk}/stock/", {"delta": 5, "reason": "receipt"}).status_code, 201)
        order = self.client.post("/api/orders/", {"customer": self.alex.pk, "items": [{"product": pk, "quantity": 1}]}, format="json")
        self.assertEqual(order.status_code, 201, {"order": order.data, "product": product.data, "db": list(Product.objects.values("id", "active"))})
        self.assertEqual(Product.objects.get(pk=pk).stock_quantity, 4)
        cash = self.client.post(f"/api/orders/{order.data['id']}/payments/", {"method": "cash", "amount": "2000.00", "cash_tendered": "2500.00"})
        self.assertEqual(cash.status_code, 201, cash.data)
        self.assertEqual(Decimal(cash.data["change"]), Decimal("500.00"))
        gcash = self.client.post(f"/api/orders/{order.data['id']}/payments/", {"method": "gcash", "amount": "1500.00", "gcash_reference": "ref123"})
        self.assertEqual(gcash.status_code, 201, gcash.data)
        self.assertEqual(self.client.post(f"/api/orders/{order.data['id']}/payments/", {"method": "gcash", "amount": "1", "gcash_reference": "ref123"}).status_code, 400)
        self.as_user(self.alex)
        self.assertEqual(Decimal(self.client.get(f"/api/orders/{order.data['id']}/").data["balance"]), Decimal("0.00"))
        self.as_user(self.other)
        self.assertEqual(self.client.get(f"/api/orders/{order.data['id']}/").status_code, 404)

    def test_prescription_owner_only_after_completed_exam(self):
        from .models import PrescriptionTemplate
        PrescriptionTemplate.objects.create(name='Synthetic approved form', fields=[{'key':'clinic_form','label':'Test field','kind':'text','required':True}], approved_by=self.owner)
        self.as_user(self.alex)
        booking = self.client.post("/api/appointments/", {"service": "eye_exam", "starts_at": self.ten.isoformat()})
        self.as_user(self.owner)
        data = {"appointment": booking.data["id"], "details": {"clinic_form": "approved test fields"}, "finalize": True}
        self.assertEqual(self.client.post("/api/prescriptions/", data, format="json").status_code, 400)
        self.client.patch(f"/api/appointments/{booking.data['id']}/", {"status": "confirmed"})
        self.client.patch(f"/api/appointments/{booking.data['id']}/", {"status": "checked_in"})
        self.client.patch(f"/api/appointments/{booking.data['id']}/", {"status": "completed"})
        self.as_user(self.staff)
        self.assertEqual(self.client.post("/api/prescriptions/", data, format="json").status_code, 403)
        self.as_user(self.owner)
        result = self.client.post("/api/prescriptions/", data, format="json")
        self.assertEqual(result.status_code, 201, result.data)
        self.as_user(self.other)
        self.assertEqual(self.client.get(f"/api/prescriptions/{result.data['id']}/").status_code, 404)
        self.as_user(self.alex)
        self.assertEqual(self.client.get(f"/api/prescriptions/{result.data['id']}/").status_code, 200)

    def test_password_reset_request_does_not_enumerate_accounts(self):
        known = self.client.post("/api/auth/password-reset/", {"email": self.alex.email})
        unknown = self.client.post("/api/auth/password-reset/", {"email": "unknown@example.com"})
        self.assertEqual(known.data, unknown.data)
        self.assertEqual(len(mail.outbox), 1)


class InputValidationTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='validation-owner', email='validation-owner@example.com', password='SecureValidation123!', role='owner')
        self.customer = User.objects.create_user(username='validation-customer', email='validation-customer@example.com', password='SecureValidation123!', role='customer')
        CustomerRecord.objects.create(user=self.customer)
        self.client.force_authenticate(self.owner)

    def test_phone_across_account_entry_points(self):
        bad = ['0912345678', '091234567890', '08123456789', '09abc456789', '+639123456789', '０９１２３４５６７８９', 9123456789, None]
        for phone in bad:
            for url in ['/api/customers/', '/api/staff/']:
                with self.subTest(phone=phone, url=url):
                    data = {'email':'new@example.com', 'first_name':'Ana', 'last_name':'Dela Cruz', 'phone':phone, 'password':'SecureTest123!'}
                    response = self.client.post(url, data, format='json')
                    self.assertEqual(response.status_code, 400, response.data)
                    self.assertIn('phone', response.data)
        response = self.client.post('/api/customers/', {'email':'new@example.com', 'first_name':'María-José', 'last_name':"Dela Cruz O’Neill", 'phone':'09123456789'}, format='json')
        self.assertEqual(response.status_code, 201, response.data)

    def test_invalid_customer_patch_is_atomic(self):
        response = self.client.patch(f'/api/customers/{self.customer.pk}/', {'first_name':'Changed', 'phone':'123'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.first_name, '')
        self.client.force_authenticate(self.customer)
        self.assertEqual(self.client.patch('/api/auth/me/', {'phone':'091234567890'}, format='json').status_code, 400)

    def test_product_numbers_and_limits(self):
        for price in ['-1', '0', 'NaN', 'Infinity', '1e3', '12.345']:
            response = self.client.post('/api/products/', {'sku':'TEST', 'name':'Frame', 'category':'frame', 'price':price}, format='json')
            self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.client.post('/api/products/', {'sku':'TEST','name':'Frame','category':'frame','price':'20.00','reorder_minimum':5,'target_stock':0}, format='json').status_code, 400)
        self.assertEqual(Product.objects.count(), 0)

    def test_invalid_order_ids_and_payment_inputs(self):
        for identifier in [1.5, True, [], 'x', 0]:
            response = self.client.post('/api/orders/', {'customer':identifier, 'items':[{'product':1,'quantity':1}]}, format='json')
            self.assertEqual(response.status_code, 400, response.data)
        order = Order.objects.create(customer=self.customer, created_by=self.owner, total=100)
        for data in [{'method':'cash','amount':'-1','cash_tendered':'5'}, {'method':'gcash','amount':'1','gcash_reference':None}, {'method':'gcash','amount':'1','gcash_reference':'x'*101}]:
            self.assertEqual(self.client.post(f'/api/orders/{order.pk}/payments/', data, format='json').status_code, 400)
        self.assertEqual(order.payments.count(), 0)

    def test_password_validation_returns_field_errors(self):
        self.client.force_authenticate(self.customer)
        response = self.client.post('/api/auth/change-password/', {'current_password':'SecureValidation123!', 'new_password':'123'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('new_password', response.data)
        self.client.force_authenticate(None)
        response = self.client.post('/api/auth/customer/register/', {'email':'register@example.com','first_name':'Ana','last_name':'Cruz','password':'123','phone':'09123456789'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('password', response.data)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class WebLoginTests(APITestCase):
    def setUp(self):
        self.customer = User.objects.create_user(username='webcustomer',email='webcustomer@example.com',password='WebPassword123!',role='customer')
        self.staff = User.objects.create_user(username='webstaff',email='webstaff@example.com',password='WebPassword123!',role='staff')
        self.owner = User.objects.create_user(username='webowner',email='webowner@example.com',password='WebPassword123!',role='owner')

    def test_login_redirects_and_private_dashboard_permissions(self):
        self.assertRedirects(self.client.get('/account/'), '/login/')
        self.assertRedirects(self.client.get('/clinic/'), '/clinic/login/')
        response = self.client.post('/login/', {'email':self.customer.email,'password':'WebPassword123!'})
        self.assertRedirects(response, '/account/')
        self.assertEqual(self.client.get('/api/auth/me/').data['role'], 'customer')
        self.assertEqual(self.client.get('/clinic/').status_code, 403)
        self.assertEqual(self.client.get('/logout/').status_code, 405)
        self.client.post('/logout/')
        for user in [self.staff,self.owner]:
            self.assertRedirects(self.client.post('/clinic/login/', {'email':user.email,'password':'WebPassword123!'}), '/clinic/')
            self.assertEqual(self.client.get('/account/').status_code, 403)
            self.client.post('/logout/')

    def test_wrong_portal_or_password_does_not_start_session(self):
        for email,password,url in [(self.customer.email,'WebPassword123!','/clinic/login/'),(self.staff.email,'WebPassword123!','/login/'),(self.customer.email,'wrong','/login/')]:
            response = self.client.post(url, {'email':email,'password':password})
            self.assertContains(response, 'incorrect for this login')
            self.assertNotIn('_auth_user_id', self.client.session)

    def test_registration_validation_and_no_role_escalation(self):
        data = {'email':'newweb@example.com','first_name':'Ana','last_name':'Cruz','phone':'091234567890','password1':'WebPassword123!','password2':'WebPassword123!','role':'owner'}
        self.assertEqual(self.client.post('/register/',data).status_code,200)
        self.assertFalse(User.objects.filter(email=data['email']).exists())
        data['phone']='09123456789'
        self.assertRedirects(self.client.post('/register/',data),'/account/')
        self.assertEqual(User.objects.get(email=data['email']).role,'customer')

    def test_csrf_protects_login_logout_and_session_api_writes(self):
        from django.test import Client
        browser = Client(enforce_csrf_checks=True)
        self.assertEqual(browser.post('/login/', {'email':self.customer.email,'password':'WebPassword123!'}).status_code,403)
        browser.get('/login/')
        csrf = browser.cookies['csrftoken'].value
        self.assertEqual(browser.post('/login/', {'email':self.customer.email,'password':'WebPassword123!','csrfmiddlewaretoken':csrf}).status_code,302)
        self.assertEqual(browser.patch('/api/auth/me/', data='{"phone":"09123456789"}', content_type='application/json').status_code,403)
        self.assertEqual(browser.post('/logout/').status_code,403)

    def test_public_home_hides_team_login(self):
        self.assertNotContains(self.client.get('/'), '/clinic/login/')
        self.assertContains(self.client.get('/login/'), '/register/')
        self.assertContains(self.client.get('/register/'), 'maxlength="11"')

    def test_password_reset_link_and_token_revocation(self):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.http import urlsafe_base64_encode
        from django.utils.encoding import force_bytes
        old = Token.objects.create(user=self.customer)
        self.assertEqual(self.client.post('/forgot-password/', {'email':self.customer.email}).status_code,302)
        self.assertIn('/reset-password/', mail.outbox[0].body)
        uid = urlsafe_base64_encode(force_bytes(self.customer.pk))
        token = default_token_generator.make_token(self.customer)
        response = self.client.get(f'/reset-password/{uid}/{token}/')
        reset_url=response.url
        self.assertEqual(self.client.post(reset_url, {'new_password1':'NewPassword456!', 'new_password2':'NewPassword456!'}).status_code,302)
        self.assertFalse(Token.objects.filter(pk=old.pk).exists())
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.check_password('NewPassword456!'))
