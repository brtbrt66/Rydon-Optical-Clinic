import uuid
from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from rest_framework.exceptions import ValidationError

from . import holds, inventory_review
from .appointment_forms import CustomerChoice
from .appointment_views import errors
from .models import InventoryReview, Product, User, StockHold
from .web_views import role_page


class ReserveForm(forms.Form):
    customer = CustomerChoice(queryset=User.objects.filter(role='customer', is_active=True).order_by('last_name', 'email'))
    quantity = forms.IntegerField(min_value=1, max_value=2147483647, initial=1)
    submission_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)


@role_page('staff', 'owner')
def reservations(request, pk=None):
    product = get_object_or_404(Product, pk=pk) if pk else None
    form = ReserveForm(request.POST if request.method == 'POST' else None)
    if product and request.method == 'POST' and form.is_valid():
        try:
            holds.reserve(actor=request.user, product_id=pk, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, errors(exc.detail))
        else:
            messages.success(request, 'Reservation saved.')
            return redirect('product-holds', pk=pk)
    query = StockHold.objects.select_related('product', 'customer', 'created_by', 'released_by').prefetch_related('uses')
    if product:
        query = query.filter(product=product)
    history = request.GET.get('history') == '1'
    if not history:
        query = query.filter(remaining__gt=0)
    return render(request, 'clinic/catalog/holds.html', {
        'is_owner': request.user.role == 'owner', 'product':product, 'form':form, 'history': history,
        'filter_query': 'history=1' if history else '', 'workspace':'holds',
        'page': Paginator(query.order_by('-pk'), 25).get_page(request.GET.get('page')),
    })


@role_page('staff', 'owner')
@require_POST
def release(request, pk, hold_id):
    get_object_or_404(Product, pk=pk)
    try:
        holds.release(actor=request.user, product_id=pk, hold_id=hold_id)
        messages.success(request, 'Remaining units released.')
    except ValidationError as exc:
        messages.error(request, errors(exc.detail))
    return redirect('product-holds', pk=pk)


@role_page('owner')
def reviews(request, pk=None):
    previous = InventoryReview.objects.order_by('-pk')
    review = get_object_or_404(previous, pk=pk) if pk else previous.first()
    if request.method == 'POST':
        try:
            if request.POST.get('action') in ('local', 'gemini'):
                review = inventory_review.generate(actor=request.user, batch=int(request.POST.get('batch', '1')),
                                                   use_gemini=request.POST['action']=='gemini')
            elif pk:
                inventory_review.decide(actor=request.user, review_id=pk, product_id=int(request.POST['product']),
                                        action=request.POST['action'], note=request.POST.get('note', ''))
                messages.success(request, 'Decision recorded. No stock changes were made.')
            else:
                raise ValueError()
        except ValidationError as exc:
            messages.error(request, errors(exc.detail))
        except (ValueError, KeyError):
            messages.error(request, 'Choose a valid batch or item.')
        return redirect('review-detail', pk=review.pk) if review else redirect('inventory-review')
    if review:
        decisions = {d.product_id: d for d in review.decisions.all()}
        for row in review.rows:
            row['decision'] = decisions.get(row['product_id'])
    flags = inventory_review.candidates()
    return render(request, 'clinic/catalog/review.html', {
        'is_owner':True, 'workspace':'review', 'review':review, 'previous':previous[:20],
        'configured':bool(settings.GEMINI_API_KEY), 'count':len(flags),
        'batches':Paginator(flags, inventory_review.BATCH_SIZE).page_range,
    })
