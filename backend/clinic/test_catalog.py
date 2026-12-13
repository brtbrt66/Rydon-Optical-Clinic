import io, tempfile
from decimal import Decimal
from datetime import datetime,time,timedelta
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from .models import User, Product, ProductCategory, StockMovement, Order, Appointment, Prescription
from . import services

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CatalogTests(TestCase):
    def setUp(self):
        self.media=tempfile.TemporaryDirectory();self.addCleanup(self.media.cleanup)
        self.settings_override=override_settings(MEDIA_ROOT=self.media.name);self.settings_override.enable();self.addCleanup(self.settings_override.disable)
        self.owner=User.objects.create_user(username='owner@example.com',email='owner@example.com',role='owner')
        self.staff=User.objects.create_user(username='staff@example.com',email='staff@example.com',role='staff')
        self.customer=User.objects.create_user(username='customer@example.com',email='customer@example.com',role='customer')
        self.category=ProductCategory.objects.get(name='Frames')
        self.data={'name':'Everyday Frame','sku':'FR-TEST','description':'Test frame','catalog_category':self.category.pk,'category':'frame','price':'1500.00','initial_stock':8,'reorder_minimum':2,'target_stock':10}
        self.client.force_login(self.owner)
    def photo(self,name='frame.png'):
        stream=io.BytesIO();Image.new('RGB',(8,8),'teal').save(stream,format='PNG')
        return SimpleUploadedFile(name,stream.getvalue(),content_type='image/png')
    def create(self,**kwargs):
        response=self.client.post(reverse('catalog-product-add'),dict(self.data,**kwargs))
        self.assertEqual(response.status_code,302,response.context['form'].errors if response.context else '')
        return Product.objects.get(sku='FR-TEST')
    def test_owner_create_photo_initial_stock_and_draft(self):
        product=self.create(image=self.photo())
        self.assertFalse(product.published);self.assertEqual(product.stock_quantity,8)
        movement=StockMovement.objects.get(product=product);self.assertEqual(movement.delta,8);self.assertEqual(movement.created_by,self.owner)
        self.assertContains(self.client.get(reverse('catalog-products')),'Everyday Frame')
        public=Client();self.assertNotContains(public.get(reverse('public-catalog')),'Everyday Frame')
        self.assertEqual(public.get(f'/api/products/{product.pk}/').status_code,404)
        self.assertEqual(self.client.post(reverse('catalog-product-add'),self.data).status_code,200)
        self.assertEqual(Product.objects.count(),1);self.assertEqual(StockMovement.objects.count(),1)
    def test_publish_customer_availability_no_quantity_and_filters(self):
        product=self.create(published='on')
        public=Client()
        response=public.get(reverse('public-catalog'),{'category':self.category.pk})
        self.assertContains(response,'Everyday Frame');self.assertContains(response,'Available');self.assertNotContains(response,'8 in stock')
        api=public.get(f'/api/products/{product.pk}/').json()
        self.assertNotIn('stock_quantity',api);self.assertEqual(api['availability'],'in_stock')
        self.assertContains(self.client.get(reverse('catalog-products'),{'q':'FR-TEST','status':'published'}),'Everyday Frame')
        self.assertNotContains(public.get(reverse('public-catalog'),{'q':'missing'}),'Everyday Frame')
        self.assertContains(public.get('/'),'Everyday Frame')
    def test_category_create_image_rename_order_duplicate_and_archive(self):
        response=self.client.post(reverse('catalog-category-add'),{'name':'Kids Frames','display_order':0,'image':self.photo()})
        self.assertEqual(response.status_code,302)
        category=ProductCategory.objects.get(name='Kids Frames');self.assertTrue(category.image)
        self.assertEqual(self.client.post(reverse('catalog-category-add'),{'name':'kids frames','display_order':1}).status_code,200)
        product=self.create(published='on')
        self.client.post(reverse('catalog-category-state',args=[self.category.pk]),{'state':'archive'})
        self.assertNotContains(Client().get(reverse('public-catalog')),'Everyday Frame')
        self.assertEqual(Client().get(f'/api/products/{product.pk}/').status_code,404)
        response=self.client.post(reverse('catalog-stock',args=[product.pk]),{'delta':2,'reason':'receipt'})
        self.assertContains(response,'Restore the product and category')
        product.refresh_from_db();self.assertEqual(product.stock_quantity,8)
        self.client.post(reverse('catalog-category-state',args=[self.category.pk]),{'state':'restore'})
        self.assertContains(Client().get(reverse('public-catalog')),'Everyday Frame')
        self.assertEqual(self.client.get(reverse('catalog-categories')).status_code,200)
    def test_archive_keeps_sale_and_price_history(self):
        product=self.create(published='on')
        order=services.create_order(customer=self.customer,item_data=[{'product_id':product.pk,'quantity':1}],actor=self.staff)
        self.client.post(reverse('catalog-product-state',args=[product.pk]),{'state':'archive'})
        self.assertTrue(order.items.filter(product=product).exists());self.assertEqual(order.items.get().unit_price,Decimal('1500.00'))
        self.assertNotContains(Client().get(reverse('public-catalog')),'Everyday Frame')
        self.assertContains(self.client.get(reverse('catalog-products'),{'status':'archived'}),'Everyday Frame')
        self.client.post(reverse('catalog-product-state',args=[product.pk]),{'state':'restore'})
        self.assertContains(Client().get(reverse('public-catalog')),'Everyday Frame')
    def test_staff_stock_only_and_no_owner_controls(self):
        product=self.create()
        self.client.force_login(self.staff)
        response=self.client.get(reverse('catalog-products'));self.assertContains(response,'Stock history');self.assertNotContains(response,'+ Add product');self.assertNotContains(response,'Manage categories')
        for name,args in [('catalog-product-add',[]),('catalog-product-edit',[product.pk]),('catalog-categories',[]),('catalog-category-add',[]),('catalog-category-edit',[self.category.pk])]:
            self.assertEqual(self.client.get(reverse(name,args=args)).status_code,403)
        self.assertEqual(self.client.post(reverse('catalog-product-state',args=[product.pk]),{'state':'archive'}).status_code,403)
        self.assertEqual(self.client.post(reverse('catalog-stock',args=[product.pk]),{'delta':3,'reason':'receipt'}).status_code,302)
        product.refresh_from_db();self.assertEqual(product.stock_quantity,11)
        self.assertContains(self.client.get(reverse('catalog-stock',args=[product.pk])),'staff@example.com')
        api=APIClient();api.force_authenticate(user=self.staff)
        self.assertEqual(api.patch(f'/api/products/{product.pk}/',{'price':'1.00'},format='json').status_code,403)
    def test_customer_anonymous_and_csrf(self):
        product=self.create()
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse('catalog-products')).status_code,403)
        self.assertEqual(self.client.post(reverse('catalog-stock',args=[product.pk]),{'delta':1,'reason':'receipt'}).status_code,403)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post(reverse('catalog-product-add'),self.data).status_code,403)
        self.assertEqual(csrf.post(reverse('catalog-category-state',args=[self.category.pk]),{'state':'archive'}).status_code,403)
        self.assertEqual(self.client.get(reverse('catalog-product-state',args=[product.pk])).status_code,403)
        self.client.force_login(self.owner);self.assertEqual(self.client.get(reverse('catalog-product-state',args=[product.pk])).status_code,405)
    def test_invalid_products_reject_all_changes(self):
        for data in [dict(self.data,price='-1'),dict(self.data,initial_stock=-1),dict(self.data,target_stock=1),dict(self.data,image=SimpleUploadedFile('bad.svg',b'<svg/>',content_type='image/svg+xml'))]:
            self.assertEqual(self.client.post(reverse('catalog-product-add'),data).status_code,200)
        self.assertEqual(Product.objects.count(),0);self.assertEqual(StockMovement.objects.count(),0)
        product=self.create()
        data=dict(self.data,name='Invalid change',price='oops')
        self.client.post(reverse('catalog-product-edit',args=[product.pk]),data)
        product.refresh_from_db();self.assertEqual(product.name,'Everyday Frame')
    def test_case_insensitive_sku_and_api_validation(self):
        product=self.create()
        api=APIClient();api.force_authenticate(user=self.owner)
        result=api.post('/api/products/',{'sku':'fr-test','name':'Other','category':'frame','price':'10.00'},format='json')
        self.assertEqual(result.status_code,400)
        result=api.patch(f'/api/products/{product.pk}/',{'catalog_category':self.category.pk,'published':True},format='json')
        self.assertEqual(result.status_code,200,result.data)
        self.assertContains(Client().get(reverse('public-catalog')),'Everyday Frame')
    def test_stock_negative_and_forged_sale_rejected(self):
        product=self.create();url=reverse('catalog-stock',args=[product.pk])
        for data in [{'delta':-20,'reason':'adjustment'},{'delta':0,'reason':'receipt'},{'delta':-1,'reason':'receipt'},{'delta':-1,'reason':'sale'}]:
            self.assertEqual(self.client.post(url,data).status_code,200)
        product.refresh_from_db();self.assertEqual(product.stock_quantity,8)
        api=APIClient();api.force_authenticate(user=self.staff)
        self.assertEqual(api.post(f'/api/products/{product.pk}/stock/',{'delta':-1,'reason':'sale'},format='json').status_code,400)
    def test_prescription_type_cannot_be_bypassed_by_custom_category(self):
        category=ProductCategory.objects.create(name='Custom lenses')
        self.data.update(category='prescription_lens',catalog_category=category.pk,initial_stock=0,reorder_minimum=0,target_stock=0)
        product=self.create(published='on')
        self.assertTrue(product.available_to_order)
        response=self.client.post(reverse('catalog-stock',args=[product.pk]),{'delta':2,'reason':'receipt'})
        self.assertContains(response,'no shelf stock')
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError): services.create_order(customer=self.customer,item_data=[{'product_id':product.pk,'quantity':1}],actor=self.staff)
        self.assertEqual(Order.objects.count(),0)
    def test_product_type_locked_with_stock_and_image_removal(self):
        self.assertEqual(self.client.post(reverse('catalog-product-add'),dict(self.data,image=self.photo('image.html'))).status_code,200)
        product=self.create(image=self.photo())
        self.assertTrue(product.image.name.endswith('.png'))
        api=APIClient();api.force_authenticate(user=self.owner)
        self.assertEqual(api.patch(f'/api/products/{product.pk}/',{'category':'prescription_lens','reorder_minimum':0,'target_stock':0},format='json').status_code,400)
        data=dict(self.data,remove_image='on');data.pop('initial_stock')
        self.assertEqual(self.client.post(reverse('catalog-product-edit',args=[product.pk]),data).status_code,302)
        product.refresh_from_db();self.assertFalse(product.image)
    def test_category_rename_display_order_and_options_permissions(self):
        response=self.client.post(reverse('catalog-category-edit',args=[self.category.pk]),{'name':'Premium Frames','display_order':9})
        self.assertEqual(response.status_code,302)
        self.category.refresh_from_db();self.assertEqual(self.category.name,'Premium Frames');self.assertEqual(self.category.display_order,9)
        data=self.client.get(reverse('catalog-category-options')).json()
        self.assertIn({'id':self.category.pk,'name':'Premium Frames'},data['categories'])
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('catalog-category-options')).status_code,403)
    def test_large_image_and_inactive_category_rejected(self):
        image=self.photo();image.size=6*1024*1024
        from .catalog_validation import validate_catalog_image
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError): validate_catalog_image(image)
        self.category.active=False;self.category.save()
        response=self.client.post(reverse('catalog-product-add'),self.data)
        self.assertEqual(response.status_code,200);self.assertEqual(Product.objects.count(),0)
    def test_stock_form_csrf_and_pagination(self):
        product=self.create()
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.staff)
        self.assertEqual(csrf.post(reverse('catalog-stock',args=[product.pk]),{'delta':1,'reason':'receipt'}).status_code,403)
        for _ in range(21): services.change_stock(product_id=product.pk,delta=1,reason='receipt',actor=self.staff)
        response=self.client.get(reverse('catalog-stock',args=[product.pk]),{'page':2})
        self.assertEqual(len(response.context['page']),2)
