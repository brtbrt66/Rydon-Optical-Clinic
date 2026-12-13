from django import forms
from .models import Product, ProductCategory
from .catalog_validation import validate_catalog_image

class ProductForm(forms.ModelForm):
    initial_stock=forms.IntegerField(min_value=0,max_value=2147483647,required=False,initial=0,help_text='Opening quantity, recorded in stock history.')
    remove_image=forms.BooleanField(required=False,label='Remove current photo')
    image=forms.ImageField(required=False,validators=[validate_catalog_image],widget=forms.FileInput(attrs={'accept':'image/jpeg,image/png,image/webp'}))
    class Meta:
        model=Product
        fields=['name','sku','description','catalog_category','category','price','image','remove_image','initial_stock','reorder_minimum','target_stock','published']
        labels={'name':'Product name','sku':'SKU','image':'Product photo','catalog_category':'Category','category':'Product type','published':'Visible on website','reorder_minimum':'Minimum stock','target_stock':'Target stock'}
        widgets={'description':forms.Textarea(attrs={'rows':3}),'price':forms.NumberInput(attrs={'min':'0.01','step':'0.01'})}
        help_texts={'category':'Prescription lenses are made to order after an eye exam. Other product types use shelf stock.'}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        categories=ProductCategory.objects.filter(active=True)
        if self.instance.pk:
            categories=ProductCategory.objects.filter(pk=self.instance.catalog_category_id)|categories
            self.fields.pop('initial_stock')
        if not self.instance.pk or not self.instance.image:
            self.fields.pop('remove_image')
        self.fields['catalog_category'].queryset=categories
        self.fields['catalog_category'].required=True
        self.fields['published'].initial=False if not self.instance.pk else self.instance.published
        for name in ['reorder_minimum','target_stock']:
            self.fields[name].max_value=2147483647
    def clean(self):
        values=super().clean()
        if values.get('category')=='prescription_lens' and any(values.get(k,0) for k in ['initial_stock','reorder_minimum','target_stock']):
            self.add_error('category','Made-to-order prescription lenses have no shelf quantities or stock thresholds.')
        if values.get('target_stock',0)<values.get('reorder_minimum',0):
            self.add_error('target_stock','Target stock must meet or exceed the minimum.')
        return values

class CategoryForm(forms.ModelForm):
    remove_image=forms.BooleanField(required=False,label='Remove current photo')
    image=forms.ImageField(required=False,validators=[validate_catalog_image],widget=forms.FileInput(attrs={'accept':'image/jpeg,image/png,image/webp'}))
    class Meta:
        model=ProductCategory
        fields=['name','image','remove_image','display_order']
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if not self.instance.pk or not self.instance.image:
            self.fields.pop('remove_image')
    def clean_name(self):
        name=self.cleaned_data['name'].strip()
        if ProductCategory.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('This category already exists.')
        return name

class StockForm(forms.Form):
    reason=forms.ChoiceField(choices=[('receipt','Stock receipt'),('adjustment','Stock adjustment')])
    delta=forms.IntegerField(min_value=-2147483647,max_value=2147483647,label='Quantity change',help_text='Positive to add stock; negative to remove stock for an adjustment.')
    def clean(self):
        data=super().clean()
        if data.get('delta')==0: self.add_error('delta','Enter a nonzero quantity.')
        if data.get('reason')=='receipt' and data.get('delta',0)<0: self.add_error('delta','Stock receipts must be positive.')
        return data
