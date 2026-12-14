from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404,redirect,render
from django.views.decorators.http import require_POST
from .models import ClinicContent,Favorite,Product
from .web_views import role_page
from .catalog_views import page_context
from .catalog_services import visible_products
from .services import audit

class ContentForm(forms.ModelForm):
    confirmed=forms.BooleanField(required=False,label='I confirm the content and any stated services, prices or policies have been approved by the clinic.')
    class Meta:
        model=ClinicContent
        fields=['title','slug','kind','body','display_order','published']
        widgets={'body':forms.Textarea(attrs={'rows':12})}
    def clean(self):
        data=super().clean()
        if data.get('published') and not data.get('confirmed'):self.add_error('confirmed','Confirm clinic approval before publishing.')
        return data

@role_page('customer')
def favorites(request):
    query=Favorite.objects.filter(customer=request.user).select_related('product__catalog_category').order_by('-created_at')
    page=Paginator(query,12).get_page(request.GET.get('page'))
    public_ids=set(visible_products().filter(pk__in=[row.product_id for row in page]).values_list('pk',flat=True))
    for row in page:row.available_in_catalog=row.product_id in public_ids
    return render(request,'clinic/favorites.html',{'page':page})

@role_page('customer')
@require_POST
def favorite_action(request,pk):
    action=request.POST.get('action')
    if action=='add':
        product=get_object_or_404(visible_products(),pk=pk)
        favorite,_=Favorite.objects.get_or_create(customer=request.user,product=product)
        messages.success(request,'Frame saved to your favorites. This does not reserve stock.')
    elif action=='remove':
        Favorite.objects.filter(customer=request.user,product_id=pk).delete()
        messages.success(request,'Frame removed from your favorites.')
    return redirect('customer-favorites')

@role_page('owner')
def content_editor(request,pk=None):
    content=get_object_or_404(ClinicContent,pk=pk) if pk else None
    form=ContentForm(request.POST if request.method=='POST' else None,instance=content)
    if request.method=='POST' and form.is_valid():
        obj=form.save(commit=False);obj.updated_by=request.user;obj.save();audit(request.user,'clinic_content_saved',obj)
        messages.success(request,'Clinic content saved.');return redirect('content-editor')
    return render(request,'clinic/content/editor.html',page_context(request,form=form,content=content,articles=ClinicContent.objects.all()))

def help_page(request):
    return render(request,'clinic/content/help.html',{'articles':ClinicContent.objects.filter(published=True)})

def article(request,slug):
    obj=get_object_or_404(ClinicContent,slug=slug,published=True)
    return render(request,'clinic/content/article.html',{'article':obj})
