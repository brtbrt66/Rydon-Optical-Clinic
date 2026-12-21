"""Disposable CI only; never run against clinic records."""
import os
import uuid
from django.core.files.base import ContentFile
from clinic import holds, inventory_review
from clinic.models import DurationApproval, InventoryDecision, AcceptanceCheck
from datetime import datetime, time, timedelta
from decimal import Decimal
from django.conf import settings
from django.utils import timezone
from clinic.models import User, CustomerRecord, Product, Appointment, Prescription, Order, Payment, StockMovement
from clinic.prescription_services import approve_template, save
from clinic import services

mode = os.environ.get('RYDON_CI_RECOVERY')
if os.environ.get('GITHUB_ACTIONS') != 'true' or settings.DB_ENGINE != 'mysql':
    raise RuntimeError('Recovery fixture is restricted to disposable MySQL CI.')
database = settings.DATABASES['default']['NAME']
if (mode, database) not in [('seed', 'rydon'), ('verify', 'rydon_restore_check')]:
    raise RuntimeError('Unexpected recovery mode or database.')

if mode == 'seed':
    owner = User.objects.create_user(username='restore-owner', email='restore-owner@example.invalid', role='owner')
    staff = User.objects.create_user(username='restore-staff', email='restore-staff@example.invalid', role='staff')
    customer = User.objects.create_user(username='restore-customer', email='restore-customer@example.invalid', role='customer')
    CustomerRecord.objects.create(user=customer, notes='Synthetic restore fixture only')
    DurationApproval.objects.create(approved_by=owner, minutes=60)
    AcceptanceCheck.objects.create(task='stock', actor=owner, version='ci', result='blocked', observation='Synthetic only')
    start = timezone.make_aware(datetime.combine(timezone.localdate()+timedelta(days=3), time(10)))
    exam = services.create_appointment(customer=customer, service='eye_exam', start=start, actor=customer)
    for status in ['confirmed', 'checked_in', 'completed']:
        exam = services.set_appointment_status(exam.pk, status, staff)
    template = approve_template(actor=owner, name='Synthetic restore form', fields=[{'key':'test_note','label':'Test note','kind':'text','required':True}])
    rx = save(appointment=exam, details={'test_note':'Synthetic data only'}, actor=owner, template_id=template.pk, finalize=True)
    product = Product.objects.create(sku='CI-RESTORE-001', name='Synthetic recovery frame', category='frame', price=1000, stock_quantity=5, reorder_minimum=2, target_stock=6)
    from io import BytesIO
    from PIL import Image
    picture = BytesIO()
    Image.new('RGB', (3, 2), 'green').save(picture, format='PNG')
    product.image.save('fixture.png',ContentFile(picture.getvalue()))
    holds.reserve(actor=staff, product_id=product.pk, customer=customer, quantity=3, submission_key=uuid.uuid4())
    order = services.create_order(customer=customer, item_data=[{'product_id':product.pk, 'quantity':2}], actor=staff, prescription_id=rx.pk)
    services.record_payment(order_id=order.pk, amount='500.00', method='cash', cash_tendered='1000.00', actor=staff)
    review = inventory_review.generate(actor=owner)
    inventory_review.decide(actor=owner, review_id=review.pk, product_id=product.pk, action='accept')
    print('Synthetic recovery fixture created; no clinic records used.')
else:
    product = Product.objects.get(sku='CI-RESTORE-001')
    order = Order.objects.get(customer__email='restore-customer@example.invalid')
    assert product.stock_quantity == 3
    assert product.reserved_quantity == 1 and product.available_quantity == 2
    assert product.holds.get().remaining == 1 and order.hold_uses.get().quantity == 2
    assert InventoryDecision.objects.get().review.rows[0]['available'] == 2
    assert services.slot_minutes() == DurationApproval.objects.get().minutes == 60
    assert AcceptanceCheck.objects.get().result == 'blocked'
    from PIL import Image
    with product.image.open('rb') as photo:
        assert Image.open(photo).getpixel((0,0)) == (0,128,0)
    print('Restored photo, duration, test log, hold, allocation and review verified.')
    assert order.total == Decimal('2000.00')
    assert order.paid == Decimal('500.00') and order.balance == Decimal('1500.00')
    assert order.items.get().unit_price == Decimal('1000.00')
    assert order.payments.get().change == Decimal('500.00')
    assert StockMovement.objects.get(order=order).balance_after == 3
    assert order.prescription.finalized_at is not None
    assert order.prescription.form_template.name == 'Synthetic restore form'
    assert order.prescription.details == {'test_note':'Synthetic data only'}
    assert order.prescription.appointment.status == 'completed'
    assert order.customer.customer_record.notes == 'Synthetic restore fixture only'
    assert not order.customer.has_usable_password()
    print('Isolated SQL restore verified: appointments, prescription/schema, sale-time prices, payment/change/balance, stock and notes.')
