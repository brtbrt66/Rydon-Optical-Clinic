"""Transactional business rules shared by API endpoints."""

from datetime import datetime, time, timedelta
from decimal import Decimal
import hashlib,json

from django.conf import settings
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied

from .models import (
    Appointment, AppointmentChange, AuditEvent, DurationApproval, Order, OrderItem, Payment,
    Prescription, Product, ScheduleLock, StockMovement, User,
)


def audit(actor, action, object_record, *, changed_fields=None):
    AuditEvent.objects.create(actor=actor, action=action, object_type=object_record.__class__.__name__, object_id=object_record.pk, changed_fields=changed_fields or [])


def service_resource(service):
    if service not in Appointment.Service.values:
        raise ValidationError({"service": "Unknown service."})
    return "staff" if service == Appointment.Service.FRAME_FITTING else "optometrist"


def slot_minutes():
    return DurationApproval.objects.order_by('-pk').values_list('minutes', flat=True).first() or settings.RYDON_SLOT_MINUTES


def slot_end(start, minutes=None):
    return start + timedelta(minutes=minutes or slot_minutes())


def day_bounds(day):
    """Local calendar-day bounds without requiring MySQL timezone tables."""
    return (timezone.make_aware(datetime.combine(day, time.min)),
            timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min)))


def validate_slot(start, minutes=None):
    if timezone.is_naive(start):
        raise ValidationError({"starts_at": "A timezone-aware date and time is required."})
    local = timezone.localtime(start)
    end_local = timezone.localtime(slot_end(start, minutes))
    if start <= timezone.now():
        raise ValidationError({"starts_at": "Choose a future date and time."})
    if local.minute % 30 or local.second or local.microsecond:
        raise ValidationError({"starts_at": "Slots start on the hour or half-hour."})
    if local.time() < time(8, 0) or end_local.date() != local.date() or end_local.time() > time(18, 0):
        raise ValidationError({"starts_at": "Clinic hours are 8:00 AM to 6:00 PM daily."})


def lock_schedule(resource, start):
    day = timezone.localtime(start).date()
    lock, _ = ScheduleLock.objects.get_or_create(resource=resource, day=day)
    ScheduleLock.objects.select_for_update().get(pk=lock.pk)


def ensure_free(resource, start, exclude_id=None, customer=None, minutes=None):
    query = Appointment.objects.filter(
        starts_at__lt=slot_end(start, minutes), ends_at__gt=start,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
    )
    query = query.filter(Q(resource=resource) | Q(customer=customer)) if customer else query.filter(resource=resource)
    if exclude_id:
        query = query.exclude(pk=exclude_id)
    if query.exists():
        raise ValidationError({"starts_at": "This service slot is already reserved."})


@transaction.atomic
def create_appointment(*, customer, service, start, actor, source="online", note="", preferred_product_ids=None):
    customer = User.objects.select_for_update().get(pk=customer.pk)
    if customer.role != User.Role.CUSTOMER or not customer.is_active:
        raise ValidationError({"customer": "Select an active customer account."})
    if actor.role == User.Role.CUSTOMER and (actor.pk != customer.pk or source != "online"):
        raise PermissionDenied()
    minutes = slot_minutes()
    validate_slot(start, minutes)
    resource = service_resource(service)
    lock_schedule(resource, start)
    ensure_free(resource, start, customer=customer, minutes=minutes)
    appointment = Appointment.objects.create(
        customer=customer, service=service, resource=resource, starts_at=start,
        ends_at=slot_end(start, minutes), created_by=actor, source=source, note=note,
    )
    if preferred_product_ids:
        from .catalog_services import visible_products
        ids=set(preferred_product_ids)
        products=list(visible_products().filter(pk__in=ids))
        if len(products)!=len(ids) or len(ids)>10:
            raise ValidationError({'preferred_products':'Select up to 10 published available catalog products.'})
        appointment.preferred_products.set(products)
    audit(actor, "appointment_created", appointment)
    return appointment


@transaction.atomic
def set_appointment_status(appointment_id, status, actor):
    if actor.role not in [User.Role.STAFF, User.Role.OWNER]:
        raise PermissionDenied()
    appointment = Appointment.objects.select_for_update().get(pk=appointment_id)
    transitions = {
        Appointment.Status.PENDING: [Appointment.Status.CONFIRMED, Appointment.Status.CANCELLED],
        Appointment.Status.CONFIRMED: [Appointment.Status.CHECKED_IN, Appointment.Status.CANCELLED],
        Appointment.Status.CHECKED_IN: [Appointment.Status.COMPLETED],
    }
    if status not in transitions.get(appointment.status, []):
        raise ValidationError({"status": "Invalid appointment status change."})
    appointment.status = status
    appointment.save(update_fields=["status", "updated_at"])
    if status in [Appointment.Status.CANCELLED, Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED]:
        appointment.changes.filter(status=AppointmentChange.Status.PENDING).update(status=AppointmentChange.Status.REJECTED, reviewed_by=actor, reviewed_at=timezone.now())
    audit(actor, "appointment_status_changed", appointment)
    return appointment


@transaction.atomic
def request_appointment_change(appointment, *, kind, actor, proposed_start=None, reason=""):
    appointment = Appointment.objects.select_for_update().get(pk=appointment.pk)
    if actor.role == User.Role.CUSTOMER and appointment.customer_id != actor.pk:
        raise PermissionDenied()
    if appointment.starts_at <= timezone.now():
        raise ValidationError("This appointment has already started. Please contact the clinic.")
    if appointment.status not in [Appointment.Status.PENDING, Appointment.Status.CONFIRMED]:
        raise ValidationError("Only pending or confirmed appointments can be changed.")
    if appointment.changes.filter(status=AppointmentChange.Status.PENDING).exists():
        raise ValidationError("There is already a pending request for this appointment.")
    if kind == AppointmentChange.Kind.RESCHEDULE:
        if not proposed_start:
            raise ValidationError({"proposed_start": "Choose a new date and time."})
        minutes = slot_minutes()
        validate_slot(proposed_start, minutes)
        if proposed_start == appointment.starts_at:
            raise ValidationError({"proposed_start": "Choose a different time."})
        # The original reservation remains occupied while staff reviews this request.
        ensure_free(appointment.resource, proposed_start, appointment.pk, customer=appointment.customer, minutes=minutes)
    elif kind == AppointmentChange.Kind.CANCEL:
        if proposed_start is not None:
            raise ValidationError({"proposed_start": "Not used for cancellation."})
    else:
        raise ValidationError({"kind": "Unknown request."})
    change = AppointmentChange.objects.create(appointment=appointment, kind=kind, proposed_start=proposed_start, reason=reason, requested_by=actor)
    audit(actor, "appointment_change_requested", change)
    return change


@transaction.atomic
def review_appointment_change(change_id, *, approve, actor):
    if actor.role not in [User.Role.STAFF, User.Role.OWNER]:
        raise PermissionDenied()
    appointment_id = AppointmentChange.objects.values_list("appointment_id", flat=True).get(pk=change_id)
    appointment = Appointment.objects.select_for_update().get(pk=appointment_id)
    change = AppointmentChange.objects.select_for_update().get(pk=change_id)
    if change.status != AppointmentChange.Status.PENDING or appointment.status not in [Appointment.Status.PENDING, Appointment.Status.CONFIRMED]:
        raise ValidationError("This request can no longer be reviewed.")
    if approve:
        if change.kind == AppointmentChange.Kind.RESCHEDULE:
            User.objects.select_for_update().get(pk=appointment.customer_id)
            minutes = slot_minutes()
            validate_slot(change.proposed_start, minutes)
            lock_schedule(appointment.resource, change.proposed_start)
            ensure_free(appointment.resource, change.proposed_start, appointment.pk, customer=appointment.customer, minutes=minutes)
            appointment.starts_at = change.proposed_start
            appointment.ends_at = slot_end(change.proposed_start, minutes)
            appointment.save(update_fields=["starts_at", "ends_at", "updated_at"])
        else:
            appointment.status = Appointment.Status.CANCELLED
            appointment.save(update_fields=["status", "updated_at"])
    change.status = AppointmentChange.Status.APPROVED if approve else AppointmentChange.Status.REJECTED
    change.reviewed_by = actor
    change.reviewed_at = timezone.now()
    change.save(update_fields=["status", "reviewed_by", "reviewed_at"])
    audit(actor, "appointment_change_reviewed", change)
    return change


def save_prescription(**kwargs):
    from .prescription_services import save
    return save(**kwargs)


@transaction.atomic
def change_stock(*, product_id, delta, reason, actor, order=None):
    if actor.role not in ['owner','staff'] or not actor.is_active:
        raise PermissionDenied()
    product = Product.objects.select_for_update().select_related('catalog_category').get(pk=product_id)
    if not product.active or (product.catalog_category and not product.catalog_category.active):
        raise ValidationError('Restore the archived product/category before changing stock.')
    if not isinstance(delta, int) or isinstance(delta, bool) or delta == 0:
        raise ValidationError({"delta": "Enter a nonzero whole-number quantity."})
    if reason not in ['receipt','adjustment','sale'] or (reason == 'receipt' and delta < 0) or (reason == 'sale' and order is None):
        raise ValidationError({'reason':'Use a receipt or adjustment; sales are recorded through POS.'})
    if product.available_to_order:
        raise ValidationError("Prescription lenses are ordered after examination; they have no shelf stock.")
    new_balance = product.stock_quantity + delta
    if new_balance > 2147483647:
        raise ValidationError({"delta": "Stock quantity exceeds the supported limit."})
    if new_balance < product.reserved_quantity:
        raise ValidationError({"delta": "Insufficient stock. Reserved units are protected."})
    product.stock_quantity = new_balance
    product.save(update_fields=["stock_quantity", "updated_at"])
    movement = StockMovement.objects.create(product=product, delta=delta, balance_after=new_balance, reason=reason, order=order, created_by=actor)
    audit(actor, "stock_changed", movement)
    return movement


@transaction.atomic
def create_order(*, customer, item_data, actor, prescription_id=None, submission_key=None, expected_total=None):
    if actor.role not in ['owner','staff'] or not actor.is_active:
        raise PermissionDenied()
    customer = User.objects.select_for_update().get(pk=customer.pk)
    fingerprint=hashlib.sha256(json.dumps({'customer':customer.pk,'items':sorted(item_data,key=lambda x:x['product_id']),'prescription':prescription_id},sort_keys=True).encode()).hexdigest()
    if submission_key:
        previous=Order.objects.filter(submission_key=submission_key).first()
        if previous:
            if previous.created_by_id != actor.pk or previous.submission_fingerprint != fingerprint:
                raise ValidationError('This sale submission has already been used for a different request.')
            return previous
    if customer.role != User.Role.CUSTOMER or not customer.is_active:
        raise ValidationError({"customer": "Select a customer account."})
    if not item_data:
        raise ValidationError({"items": "Add at least one product."})
    identifiers = [row["product_id"] for row in item_data]
    if len(set(identifiers)) != len(identifiers):
        raise ValidationError({"items": "List each product once with its total quantity."})
    products = {p.pk: p for p in Product.objects.select_for_update().filter(pk__in=identifiers, active=True).order_by("pk")}
    if len(products) != len(identifiers):
        raise ValidationError({"items": "A product is missing or inactive."})
    if any(p.catalog_category_id and not p.catalog_category.active for p in products.values()):
        raise ValidationError({'items':'A product category is archived.'})
    needs_rx = any(products[row["product_id"]].available_to_order for row in item_data)
    prescription=None
    if needs_rx or prescription_id:
        query=Prescription.objects.filter(appointment__customer=customer,finalized_at__isnull=False).order_by('-finalized_at','-pk')
        prescription=query.filter(pk=prescription_id).first() if prescription_id else query.first()
        if not prescription:
            raise ValidationError({'prescription':'Select a finalized prescription belonging to this customer.'})
    total = Decimal("0.00")
    for row in item_data:
        quantity = row["quantity"]
        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1:
            raise ValidationError({"items": "Quantities must be positive whole numbers."})
        product = products[row["product_id"]]
        if not product.available_to_order and product.available_quantity < quantity:
            own = sum(product.holds.filter(customer=customer, remaining__gt=0).values_list('remaining', flat=True))
            if quantity > product.available_quantity + own:
                raise ValidationError({"items": f"Insufficient stock for {product.sku}. Other customers’ holds are protected."})
        total += product.price * quantity
    if total > Decimal("9999999999.99"):
        raise ValidationError({"items": "Order total exceeds the supported amount."})
    if expected_total is not None and total != Decimal(str(expected_total)):
        raise ValidationError('Product prices changed. Review the current total before confirming.')
    try:
        with transaction.atomic():
            order = Order.objects.create(customer=customer, total=total, created_by=actor, prescription=prescription, submission_key=submission_key, submission_fingerprint=fingerprint)
    except IntegrityError as exc:
        raise ValidationError('This sale submission has already been used. Reload the POS.') from exc
    for row in item_data:
        product = products[row["product_id"]]
        OrderItem.objects.create(order=order, product=product, quantity=row["quantity"], unit_price=product.price)
        if not product.available_to_order:
            from .holds import apply_to_sale
            apply_to_sale(product, row['quantity'], order, actor)
            change_stock(product_id=product.pk, delta=-row["quantity"], reason=StockMovement.Reason.SALE, actor=actor, order=order)
    audit(actor, "order_created", order)
    return order


@transaction.atomic
def record_payment(*, order_id, amount, method, actor, cash_tendered=None, gcash_reference="", submission_key=None):
    if actor.role not in ['owner','staff'] or not actor.is_active:
        raise PermissionDenied()
    order = Order.objects.select_for_update().get(pk=order_id)
    amount = Decimal(str(amount))
    fingerprint=hashlib.sha256(json.dumps({'order':order_id,'amount':str(amount),'method':method,'cash':str(cash_tendered),'reference':gcash_reference.strip().upper()},sort_keys=True).encode()).hexdigest()
    if submission_key:
        previous=Payment.objects.filter(submission_key=submission_key).first()
        if previous:
            if previous.recorded_by_id != actor.pk or previous.submission_fingerprint != fingerprint:
                raise ValidationError('This payment submission has already been used for a different request.')
            return previous
    if amount <= 0 or amount > order.balance:
        raise ValidationError({"amount": "Payment must be positive and no more than the outstanding balance."})
    if method == Payment.Method.CASH:
        if cash_tendered is None or Decimal(str(cash_tendered)) < amount:
            raise ValidationError({"cash_tendered": "Cash tendered must cover the payment."})
        if gcash_reference:
            raise ValidationError({"gcash_reference": "Not used for cash payments."})
        tendered = Decimal(str(cash_tendered))
        change = tendered - amount
    elif method == Payment.Method.GCASH:
        if not gcash_reference.strip():
            raise ValidationError({"gcash_reference": "Enter the GCash transaction reference."})
        if cash_tendered is not None:
            raise ValidationError({"cash_tendered": "Not used for GCash payments."})
        gcash_reference = gcash_reference.strip().upper()
        if Payment.objects.filter(method=Payment.Method.GCASH, gcash_reference=gcash_reference).exists():
            raise ValidationError({"gcash_reference": "This reference has already been recorded."})
        tendered = None
        change = Decimal("0.00")
    else:
        raise ValidationError({"method": "Use cash or GCash."})
    try:
        with transaction.atomic():
            payment = Payment.objects.create(order=order, method=method, amount=amount, cash_tendered=tendered, change=change, gcash_reference=gcash_reference if method == Payment.Method.GCASH else None, recorded_by=actor, submission_key=submission_key, submission_fingerprint=fingerprint)
    except IntegrityError as exc:
        raise ValidationError('This reference or payment submission has already been recorded.') from exc
    audit(actor, "payment_recorded", payment)
    return payment


@transaction.atomic
def set_order_status(order_id, status, actor):
    if actor.role not in ["owner","staff"] or not actor.is_active:
        raise PermissionDenied()
    order = Order.objects.select_for_update().get(pk=order_id)
    transitions = {Order.Status.ORDERED: Order.Status.PREPARING, Order.Status.PREPARING: Order.Status.READY, Order.Status.READY: Order.Status.RELEASED}
    if transitions.get(order.status) != status:
        raise ValidationError({"status": "Follow Ordered → Preparing → Ready for Pickup → Released."})
    if status == Order.Status.RELEASED and order.balance > 0:
        raise ValidationError({"status":"Settle the remaining balance before releasing the order."})
    order.status = status
    order.save(update_fields=["status", "updated_at"])
    audit(actor, "order_status_changed", order)
    return order


def available_slots(day, service, *, customer=None, exclude_id=None):
    """Display choices only; create/review rechecks the slot under database locks."""
    resource = service_resource(service)
    opening = timezone.make_aware(datetime.combine(day, time(8)))
    closing = timezone.make_aware(datetime.combine(day, time(18)))
    occupied = Appointment.objects.filter(starts_at__lt=closing, ends_at__gt=opening, status__in=['pending','confirmed','checked_in'])
    occupied = occupied.filter(Q(resource=resource) | Q(customer=customer)) if customer else occupied.filter(resource=resource)
    if exclude_id:
        occupied = occupied.exclude(pk=exclude_id)
    occupied = list(occupied.values_list('starts_at','ends_at'))
    choices = []
    current = opening
    minutes = slot_minutes()
    while slot_end(current, minutes) <= closing:
        if current > timezone.now() and not any(a < slot_end(current, minutes) and b > current for a,b in occupied):
            choices.append(current)
        current += timedelta(minutes=30)
    return choices
