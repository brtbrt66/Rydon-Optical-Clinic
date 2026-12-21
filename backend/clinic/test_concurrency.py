"""Run these transaction races on MySQL; SQLite cannot verify row locking."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier
import uuid
from django.db import close_old_connections
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from .models import User, Product, Order, Payment, Appointment
from . import services


@skipUnlessDBFeature('has_select_for_update')
@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class MySQLConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username='race-staff', email='race-staff@example.com', role='staff')
        self.one = User.objects.create_user(username='race-one', email='race-one@example.com', role='customer')
        self.two = User.objects.create_user(username='race-two', email='race-two@example.com', role='customer')
        self.product = Product.objects.create(sku='RACE', name='Synthetic frame', category='frame', price=1000, stock_quantity=1)

    def race(self, callbacks):
        barrier = Barrier(len(callbacks))
        def run(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=15)
                callback()
                return 'saved'
            except ValidationError:
                return 'rejected'
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:
            return list(pool.map(run, callbacks))

    def order(self, customer, key=None):
        return services.create_order(customer=customer, item_data=[{'product_id':self.product.pk,'quantity':1}], actor=self.staff, submission_key=key)

    def test_two_customers_cannot_buy_the_last_frame(self):
        self.assertCountEqual(self.race([lambda:self.order(self.one), lambda:self.order(self.two)]), ['saved','rejected'])
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 0)
        self.assertEqual(Order.objects.count(), 1)

    def test_parallel_identical_sales_only_decrement_stock_once(self):
        key = uuid.uuid4()
        self.assertEqual(self.race([lambda:self.order(self.one,key), lambda:self.order(self.one,key)]), ['saved','saved'])
        self.assertEqual(Order.objects.count(), 1)
        self.product.refresh_from_db(); self.assertEqual(self.product.stock_quantity, 0)

    def test_parallel_payments_cannot_overpay_the_balance(self):
        order = self.order(self.one)
        def pay():
            services.record_payment(order_id=order.pk, amount='700.00', method='cash', cash_tendered='700.00', actor=self.staff)
        self.assertCountEqual(self.race([pay,pay]), ['saved','rejected'])
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(order.balance, 300)

    def test_parallel_same_slot_has_one_reservation(self):
        day = timezone.localdate()+timedelta(days=3)
        start = timezone.make_aware(datetime.combine(day,time(10)))
        def book(customer):
            services.create_appointment(customer=customer, service='eye_exam', start=start, actor=customer)
        self.assertCountEqual(self.race([lambda:book(self.one),lambda:book(self.two)]), ['saved','rejected'])
        self.assertEqual(Appointment.objects.count(), 1)

    def test_reservation_racing_sale_protects_last_unit(self):
        from .holds import reserve
        def hold():
            reserve(actor=self.staff,product_id=self.product.pk,customer=self.one,quantity=1,submission_key=uuid.uuid4())
        self.assertCountEqual(self.race([hold,lambda:self.order(self.two)]), ['saved','rejected'])
        self.product.refresh_from_db()
        self.assertEqual(self.product.available_quantity,0)
        self.assertEqual(self.product.reserved_quantity + Order.objects.count(),1)

    def test_parallel_holds_cannot_oversubscribe(self):
        from .holds import reserve
        def hold(customer):
            reserve(actor=self.staff,product_id=self.product.pk,customer=customer,quantity=1,submission_key=uuid.uuid4())
        self.assertCountEqual(self.race([lambda:hold(self.one),lambda:hold(self.two)]), ['saved','rejected'])
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity,1)
