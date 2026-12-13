from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q,F,Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404,redirect,render
from django.views.decorators.http import require_POST
from rest_framework.exceptions import ValidationError
from .models import Product,ProductCategory
from .catalog_forms import ProductForm,CategoryForm,StockForm
from . import catalog_services,services
from .customer_views import errors
from .web_views import role_page

TEAM=('owner','staff')

def page_context(request,**values):
    return {'is_owner':request.user.role=='owner',**values}

@role_page(*TEAM)
def products(request):
    query=Product.objects.select_related('catalog_category').order_by('name','pk')
    q=request.GET.get('q','')[:150];category=request.GET.get('category','');status=request.GET.get('status','')
    if q: query=query.filter(Q(name__icontains=q)|Q(sku__icontains=q))
    if category.isdigit(): query=query.filter(catalog_category_id=category)
    if status=='archived': query=query.filter(active=False)
    else:
        query=query.filter(active=True)
        if status=='draft': query=query.filter(published=False)
        elif status=='published': query=query.filter(published=True)
        elif status=='low': query=query.exclude(category='prescription_lens').filter(stock_quantity__lte=F('reorder_minimum'))
    params=request.GET.copy();params.pop('page',None)
    return render(request,'clinic/catalog/products.html',page_context(request,page=Paginator(query,15).get_page(request.GET.get('page')),categories=ProductCategory.objects.all(),q=q,selected_category=category,status=status,filter_query=params.urlencode(),product_count=Product.objects.filter(active=True).count(),category_count=ProductCategory.objects.filter(active=True).count(),low_count=Product.objects.filter(active=True).exclude(category='prescription_lens').filter(stock_quantity__lte=F('reorder_minimum')).count()))

@role_page('owner')
def product_edit(request,pk=None):
    instance=get_object_or_404(Product,pk=pk) if pk else None
    form=ProductForm(request.POST if request.method=='POST' else None,request.FILES if request.method=='POST' else None,instance=instance)
    if request.method=='POST' and form.is_valid():
        data={key:form.cleaned_data[key] for key in ['name','sku','description','category','price','reorder_minimum','target_stock','published']}
        data['catalog_category']=form.cleaned_data['catalog_category'].pk
        if 'image' in request.FILES: data['image']=request.FILES['image']
        elif form.cleaned_data.get('remove_image'): data['image']=None
        try:
            product=catalog_services.save_product(actor=request.user,data=data,instance=instance,initial_stock=form.cleaned_data.get('initial_stock') or 0)
        except ValidationError as exc: errors(form,exc.detail)
        else:
            messages.success(request,'Product saved. '+('Published on the website.' if product.published and product.active and product.catalog_category.active else 'Hidden from the website.'))
            return redirect('catalog-products')
    return render(request,'clinic/catalog/form.html',page_context(request,form=form,title='Edit product' if pk else 'Add product',product=instance,product_form=True))

@role_page('owner')
def categories(request):
    return render(request,'clinic/catalog/categories.html',page_context(request,categories=ProductCategory.objects.annotate(product_count=Count('products'))))

@role_page('owner')
def category_edit(request,pk=None):
    category=get_object_or_404(ProductCategory,pk=pk) if pk else None
    form=CategoryForm(request.POST if request.method=='POST' else None,request.FILES if request.method=='POST' else None,instance=category)
    if request.method=='POST' and form.is_valid():
        try: catalog_services.save_category(actor=request.user,form=form)
        except ValidationError as exc: errors(form,exc.detail)
        else:
            messages.success(request,'Category saved.');return redirect('catalog-categories')
    return render(request,'clinic/catalog/form.html',page_context(request,form=form,title='Edit category' if pk else 'Add category',category=category))

@role_page('owner')
@require_POST
def archive(request,kind,pk):
    get_object_or_404(Product if kind=='product' else ProductCategory,pk=pk)
    state=request.POST.get('state')
    if state not in ['archive','restore']: messages.error(request,'Select archive or restore.')
    else:
        catalog_services.archive(actor=request.user,kind=kind,pk=pk,active=state=='restore')
        messages.success(request,'Restored.' if state=='restore' else 'Archived. Past records are retained.')
    return redirect('catalog-products' if kind=='product' else 'catalog-categories')

@role_page(*TEAM)
def stock(request,pk):
    product=get_object_or_404(Product.objects.select_related('catalog_category'),pk=pk)
    form=StockForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try: services.change_stock(product_id=pk,actor=request.user,**form.cleaned_data)
        except ValidationError as exc: errors(form,exc.detail)
        else:
            messages.success(request,'Stock updated.');return redirect('catalog-stock',pk=pk)
    history=product.movements.select_related('created_by').order_by('-created_at','-pk')
    return render(request,'clinic/catalog/stock.html',page_context(request,product=product,form=form,page=Paginator(history,20).get_page(request.GET.get('page'))))

def catalog(request):
    categories=ProductCategory.objects.filter(active=True)
    products=catalog_services.visible_products().order_by('name','pk')
    selected=request.GET.get('category','');q=request.GET.get('q','')[:150]
    if selected.isdigit(): products=products.filter(catalog_category_id=selected)
    if q: products=products.filter(name__icontains=q)
    params=request.GET.copy();params.pop('page',None)
    return render(request,'clinic/catalog/public.html',{'categories':categories,'page':Paginator(products,12).get_page(request.GET.get('page')),'selected_category':selected,'q':q,'filter_query':params.urlencode()})


@role_page('owner')
def category_options(request):
    return JsonResponse({'categories': list(ProductCategory.objects.filter(active=True).values('id','name'))})
