"""Rank verified inventory flags. Neither the model nor a decision can write stock."""
import http.client
import json
import re
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .catalog_services import owner
from .models import InventoryDecision, InventoryReview, OrderItem, Product
from .services import audit

BATCH_SIZE = 25
SCHEMA = {
    'type': 'object', 'required': ['ranking'],
    'properties': {'ranking': {'type': 'array', 'items': {
        'type': 'object', 'required': ['index', 'reason'],
        'properties': {
            'index': {'type': 'integer'},
            'reason': {'type': 'string', 'enum': ['threshold', 'depleted', 'held', 'sales', 'excess']},
        },
    }}},
}


def candidates(product_id=None):
    products = Product.objects.filter(active=True, category__in=['frame', 'contact_lens']).filter(
        Q(catalog_category__active=True) | Q(catalog_category__isnull=True))
    if product_id is not None:
        products = products.filter(pk=product_id)
    now = timezone.now()
    sales = dict(OrderItem.objects.filter(
        product_id__in=products, order__created_at__gte=now-timedelta(days=30), order__created_at__lte=now
    ).values('product_id').annotate(units=Sum('quantity')).values_list('product_id', 'units'))
    result = []
    for product in products:
        available = product.available_quantity
        target = product.target_stock
        if not target:
            continue
        if available <= product.reorder_minimum:
            flag = 'replenish'
        elif available > target:
            flag = 'excess'
        else:
            continue
        result.append(dict(product_id=product.pk, sku=product.sku, kind=product.category,
                           on_hand=product.stock_quantity, reserved=product.reserved_quantity,
                           available=available, minimum=product.reorder_minimum, target=target,
                           units_30d=sales.get(product.pk, 0), flag=flag, gap=abs(target-available)))
    return sorted(result, key=lambda r: (r['flag'] != 'replenish', r['available'] != 0, -r['gap'], r['sku']))


def reasons(row):
    """Map reason codes to exact evidence, never display unverified model text."""
    if row['flag'] == 'excess':
        return {'excess': f"{row['available']} available is {row['gap']} above the target of {row['target']}."}
    options = {'threshold': f"{row['available']} available is at or below the minimum of {row['minimum']}."}
    if row['available'] == 0:
        options['depleted'] = 'No units remain available.'
    if row['reserved']:
        options['held'] = f"{row['reserved']} of {row['on_hand']} units are reserved."
    if row['units_30d']:
        options['sales'] = f"{row['units_30d']} units sold in the last 30 days. Only {row['available']} remain available."
    return options


def _rank(rows):
    if not re.fullmatch(r'gemini-[a-zA-Z0-9.\-]{1,70}', settings.GEMINI_MODEL):
        raise ValueError('Unsupported model identifier')
    # Deliberate allowlist. No free text, SKU, patient, staff, price or transaction identifiers.
    facts = [{**{k: row[k] for k in ('kind','on_hand','reserved','available','minimum','target','units_30d','flag')},
              'index': i, 'allowed_reasons': list(reasons(row))} for i, row in enumerate(rows)]
    prompt = ('Rank all inventory flags for manual review, most urgent first. Return each index once. '
              'Prioritize stockouts, recent sales and holds, then excess relative to target. '
              'For each index select its strongest allowed reason code. Zero sales can mean missing history. '
              'Use only these observations. ' + json.dumps(facts))
    body = json.dumps({'contents': [{'parts': [{'text': prompt}]}],
                       'generationConfig': {'responseMimeType':'application/json','responseJsonSchema':SCHEMA}})
    client = http.client.HTTPSConnection('generativelanguage.googleapis.com', timeout=10)
    try:
        client.request('POST', f'/v1beta/models/{settings.GEMINI_MODEL}:generateContent', body,
                       {'x-goog-api-key': settings.GEMINI_API_KEY, 'Content-Type': 'application/json'})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError('Review unavailable')
        candidate = json.loads(response.read(131073))['candidates'][0]
    finally:
        client.close()
    if candidate['finishReason'] != 'STOP':
        raise ValueError('Incomplete response')
    parts = candidate['content']['parts']
    ranking = json.loads(''.join(p['text'] for p in parts if not p.get('thought')))['ranking']
    if not isinstance(ranking, list) or len(ranking) != len(rows):
        raise ValueError('Incomplete ranking')
    seen, result = set(), []
    for entry in ranking:
        index = entry['index']
        if type(index) is not int or not 0 <= index < len(rows) or index in seen:
            raise ValueError('Invalid ranking')
        seen.add(index)
        row = rows[index]
        result.append(dict(row, explanation=reasons(row)[entry['reason']]))
    return result


def generate(*, actor, batch=1, use_gemini=False):
    owner(actor)
    if type(batch) is not int or batch < 1:
        raise ValidationError('Choose a valid batch.')
    rows = candidates()[(batch-1)*BATCH_SIZE:batch*BATCH_SIZE]
    if not rows:
        raise ValidationError('No flags in this batch. Check stock and targets.')
    source, model = 'local', ''
    if use_gemini and settings.GEMINI_API_KEY:
        try:
            rows = _rank(rows)
            source, model = 'gemini', settings.GEMINI_MODEL
        except (OSError, http.client.HTTPException, TypeError, ValueError, LookupError, AttributeError, RecursionError):
            source = 'fallback'
    if source != 'gemini':
        rows = [dict(row, explanation=next(iter(reasons(row).values()))) for row in rows]
    with transaction.atomic():
        review = InventoryReview.objects.create(created_by=actor, source=source, model_name=model, rows=rows)
        audit(actor, 'inventory_review_created', review)
    return review


@transaction.atomic
def decide(*, actor, review_id, product_id, action, note=''):
    owner(actor)
    note = note.strip()
    if action not in ('accept', 'dismiss', 'override') or len(note) > 300 or (action == 'override' and not note):
        raise ValidationError('Choose a decision. An override requires a replacement plan of up to 300 characters.')
    review = InventoryReview.objects.select_for_update().get(pk=review_id)
    row = next((item for item in review.rows if item['product_id'] == product_id), None)
    if not row or review.decisions.filter(product_id=product_id).exists():
        raise ValidationError('Select an undecided item in this review.')
    Product.objects.select_for_update().get(pk=product_id)
    current = candidates(product_id)
    if not current or any(row[k] != v for k, v in current[0].items()):
        raise ValidationError('Stock, targets or sales changed. Generate a fresh review.')
    decision = review.decisions.create(actor=actor, product_id=product_id, action=action, note=note)
    audit(actor, 'inventory_' + action, decision)
    return decision
