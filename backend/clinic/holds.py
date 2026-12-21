"""All changes to a SKU's holds serialize on its product row."""
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import HoldUse, Product, StockHold, User
from .services import audit


def _team(actor):
    if not actor.is_active or actor.role not in ('staff', 'owner'):
        raise PermissionDenied()


def _adjust(product, delta):
    product.reserved_quantity += delta
    product.save(update_fields=['reserved_quantity', 'updated_at'])


@transaction.atomic
def reserve(*, actor, product_id, customer, quantity, submission_key):
    _team(actor)
    if type(quantity) is not int or quantity < 1:
        raise ValidationError('Enter a positive whole quantity.')
    customer = User.objects.select_for_update().get(pk=customer.pk)
    if not customer.is_active or customer.role != 'customer':
        raise ValidationError('Choose an active customer.')
    product = Product.objects.select_for_update().get(pk=product_id)
    existing = StockHold.objects.filter(submission_key=submission_key).first()
    if existing:
        if (existing.product_id, existing.customer_id, existing.created_by_id, existing.quantity) != (
                product_id, customer.pk, actor.pk, quantity):
            raise ValidationError('This form has already been used. Reload the page.')
        return existing
    if product.available_to_order or not product.active or (product.catalog_category_id and not product.catalog_category.active):
        raise ValidationError('Choose an active shelf product.')
    if quantity > product.available_quantity:
        raise ValidationError('Insufficient available stock. Check existing holds.')
    try:
        with transaction.atomic():
            hold = StockHold.objects.create(product=product, customer=customer, created_by=actor,
                                            quantity=quantity, remaining=quantity, submission_key=submission_key)
    except IntegrityError as exc:
        raise ValidationError('This form has already been used.') from exc
    _adjust(product, quantity)
    audit(actor, 'stock_reserved', hold)
    return hold


@transaction.atomic
def release(*, actor, product_id, hold_id):
    _team(actor)
    product = Product.objects.select_for_update().get(pk=product_id)
    hold = product.holds.select_for_update().filter(pk=hold_id, remaining__gt=0).first()
    if not hold:
        raise ValidationError('This reservation is no longer active.')
    _adjust(product, -hold.remaining)
    hold.remaining = 0
    hold.released_at, hold.released_by = timezone.now(), actor
    hold.save(update_fields=['remaining', 'released_at', 'released_by'])
    audit(actor, 'stock_released', hold)


def apply_to_sale(product, quantity, order, actor):
    """Called only inside create_order, with the customer and products locked."""
    if not product.reserved_quantity:
        return
    holds = product.holds.select_for_update().filter(customer_id=order.customer_id, remaining__gt=0).order_by('pk')
    used = 0
    for hold in holds:
        amount = min(quantity - used, hold.remaining)
        hold.remaining -= amount
        hold.save(update_fields=['remaining'])
        HoldUse.objects.create(hold=hold, order=order, quantity=amount)
        audit(actor, 'stock_hold_used', hold)
        used += amount
        if used == quantity:
            break
    if used:
        _adjust(product, -used)
