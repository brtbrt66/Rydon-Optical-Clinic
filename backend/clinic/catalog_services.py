from django.db import transaction, IntegrityError
from rest_framework.exceptions import PermissionDenied, ValidationError
from .models import Product, ProductCategory
from .serializers import ProductWriteSerializer
from .services import audit, change_stock

def owner(actor):
    if not actor.is_active or actor.role!='owner': raise PermissionDenied()

def visible_products():
    from django.db.models import Q
    return Product.objects.filter(active=True,published=True).filter(Q(catalog_category__active=True)|Q(catalog_category__isnull=True)).select_related('catalog_category','family')

@transaction.atomic
def save_product(*,actor,data,instance=None,initial_stock=0):
    owner(actor)
    if instance:
        instance=Product.objects.select_for_update().get(pk=instance.pk)
    serializer=ProductWriteSerializer(instance,data=data,partial=instance is not None)
    serializer.is_valid(raise_exception=True)
    if initial_stock and serializer.validated_data.get('category')=='prescription_lens':
        raise ValidationError({'initial_stock':'Made-to-order lenses have no shelf stock.'})
    try:
        with transaction.atomic(): product=serializer.save()
    except IntegrityError as exc: raise ValidationError({'sku':'This SKU already exists.'}) from exc
    if not instance and initial_stock:
        change_stock(product_id=product.pk,delta=initial_stock,reason='receipt',actor=actor)
    audit(actor,'product_updated' if instance else 'product_created',product,changed_fields=list(serializer.validated_data))
    return product

@transaction.atomic
def save_category(*,actor,form):
    owner(actor)
    category=form.save(commit=False)
    if form.cleaned_data.get('remove_image'): category.image=None
    try:
        with transaction.atomic(): category.save()
    except IntegrityError as exc: raise ValidationError({'name':'This category already exists.'}) from exc
    audit(actor,'category_saved',category,changed_fields=list(form.changed_data))
    return category

@transaction.atomic
def archive(*,actor,kind,pk,active):
    owner(actor)
    model=Product if kind=='product' else ProductCategory
    obj=model.objects.select_for_update().get(pk=pk)
    obj.active=active;obj.save(update_fields=['active'])
    audit(actor,f'{kind}_restored' if active else f'{kind}_archived',obj,changed_fields=['active'])
    return obj
