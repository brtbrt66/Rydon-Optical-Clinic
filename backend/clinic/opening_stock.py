"""Preview and confirm a create-only inventory import. Never replace existing SKUs."""
import csv
import io

from django import forms
from django.contrib import messages
from django.core import signing
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from rest_framework.exceptions import ValidationError

from .appointment_views import errors
from .catalog_services import save_product
from .models import Product
from .serializers import ProductWriteSerializer
from .validation import WholeNumberField
from .web_views import role_page

COLUMNS = ['sku', 'name', 'category', 'price', 'initial_stock', 'reorder_minimum', 'target_stock']
SALT = 'clinic.opening-stock.v1'


class Upload(forms.Form):
    file = forms.FileField(label='Opening inventory CSV', widget=forms.FileInput(attrs={'accept':'.csv'}))


def validate_csv(upload):
    if upload.size > 128 * 1024:
        raise ValueError('Choose a CSV up to 128 KB.')
    reader = csv.reader(io.StringIO(upload.read().decode('utf-8-sig')), strict=True)
    if next(reader, None) != COLUMNS:
        raise ValueError('Use the exact column headings in the template.')
    seen, rows = set(), []
    for number, values in enumerate(reader, 2):
        if not values:
            continue
        if len(rows) >= 100 or len(values) != len(COLUMNS):
            raise ValueError(f'Row {number} needs seven fields. Limit each file to 100 products.')
        row = dict(zip(COLUMNS, (value.strip() for value in values)))
        if any(not value or '\x00' in value for value in row.values()):
            raise ValueError(f'Row {number} has a missing or invalid value.')
        if row['sku'].casefold() in seen:
            raise ValueError(f'Duplicate SKU on row {number}.')
        seen.add(row['sku'].casefold())
        try:
            count = WholeNumberField(min_value=0, max_value=2147483647).run_validation(row['initial_stock'])
            serializer = ProductWriteSerializer(data={k:v for k,v in row.items() if k != 'initial_stock'})
            serializer.is_valid(raise_exception=True)
        except ValidationError as exc:
            raise ValueError(f'Row {number} — {errors(exc.detail)}') from exc
        if row['category'] == Product.Category.PRESCRIPTION_LENS and count:
            raise ValueError(f'Row {number} — Prescription lenses must have zero opening stock.')
        rows.append(row)
    if not rows:
        raise ValueError('Enter at least one product.')
    return rows


@transaction.atomic
def create_drafts(actor, rows):
    for row in rows:
        data = {k:v for k,v in row.items() if k != 'initial_stock'}
        save_product(actor=actor, data=dict(data, published=False), initial_stock=int(row['initial_stock']))


@role_page('owner')
def opening(request):
    if request.method == 'GET' and 'template' in request.GET:
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="Rydon-opening-stock.csv"'
        csv.writer(response).writerow(COLUMNS)
        return response
    form, rows, token = Upload(), [], ''
    if request.method == 'POST' and 'preview' in request.POST:
        try:
            payload = signing.loads(request.POST['preview'], salt=SALT, max_age=900)
            if payload['owner'] != request.user.pk or request.POST.get('confirm') != 'yes':
                raise signing.BadSignature()
            create_drafts(request.user, payload['rows'])
        except (signing.BadSignature, ValueError, TypeError):
            messages.error(request, 'Invalid or expired confirmation. Preview the file again.')
        except ValidationError as exc:
            messages.error(request, 'No products imported. ' + errors(exc.detail))
        else:
            messages.success(request, f"Created {len(payload['rows'])} draft products with opening balances.")
            return redirect('catalog-products')
    elif request.method == 'POST':
        form = Upload(request.POST, request.FILES)
        if form.is_valid():
            try:
                rows = validate_csv(form.cleaned_data['file'])
                token = signing.dumps({'owner':request.user.pk, 'rows':rows}, salt=SALT, compress=True)
            except (UnicodeError, csv.Error):
                form.add_error('file', 'Choose a valid UTF-8 CSV.')
            except ValueError as exc:
                form.add_error('file', str(exc))
    return render(request, 'clinic/opening.html', {'is_owner':True, 'workspace':'setup', 'form':form,
                                                    'rows':rows, 'token':token})
