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
        self.as_user(self.other)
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
