from decimal import Decimal
import tempfile
from django.test import TestCase,Client,override_settings
from django.urls import reverse
from .models import User,Product,ProductCategory,ProductFamily,ProductPhoto

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class VariantTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)
        self.owner=User.objects.create_user(username='owner@example.com',email='owner@example.com',role='owner')
        self.staff=User.objects.create_user(username='staff@example.com',email='staff@example.com',role='staff')
        self.family=ProductFamily.objects.create(name='Test model',shape='round',material='Metal')
        category=ProductCategory.objects.get(name='Frames')
        self.one=Product.objects.create(sku='V-ONE',name='Round Gold',category='frame',catalog_category=category,family=self.family,color='Gold',size='Narrow',price=1000,stock_quantity=4,lens_width=50,bridge_width=18,temple_length=140)
        self.two=Product.objects.create(sku='V-TWO',name='Round Black',category='frame',catalog_category=category,family=self.family,color='Black',size='Wide',price=2000,stock_quantity=0)
        self.client.force_login(self.owner)
    def test_variant_page_preserves_separate_stock_and_hides_drafts(self):
        response=Client().get(reverse('public-product',args=[self.one.pk]))
        self.assertContains(response,'Gold');self.assertContains(response,'Black');self.assertContains(response,'50.00 mm');self.assertContains(response,'Out of stock')
        self.assertNotContains(response,'4 in stock')
        self.two.published=False;self.two.save()
        response=Client().get(reverse('public-product',args=[self.one.pk]));self.assertNotContains(response,'Black')
        self.assertEqual(Client().get(reverse('public-product',args=[self.two.pk])).status_code,404)
        self.one.refresh_from_db();self.assertEqual(self.one.stock_quantity,4)
    def test_filters_sort_and_invalid_ranges(self):
        url=reverse('public-catalog')
        for query in [{'color':'Gold'},{'size':'Narrow'},{'min_price':'0','max_price':'1500'},{'available':'on'}]:
            response=Client().get(url,query);self.assertContains(response,'Round Gold');self.assertNotContains(response,'Round Black')
        response=Client().get(url,{'shape':'round','material':'Metal','sort':'price_high'})
        self.assertEqual([p.pk for p in response.context['page']],[self.two.pk,self.one.pk])
        response=Client().get(url,{'min_price':2000,'max_price':1000});self.assertContains(response,'Maximum price must meet')
    def test_ungrouped_product_detail_and_owner_family_controls(self):
        self.one.family=None;self.one.save()
        self.assertEqual(Client().get(reverse('public-product',args=[self.one.pk])).status_code,200)
        self.assertEqual(self.client.post(reverse('catalog-families'),{'name':'New model','shape':'square','material':'Acetate','description':'Example'}).status_code,302)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('catalog-families')).status_code,403)
        self.assertEqual(self.client.get(reverse('catalog-photos',args=[self.one.pk])).status_code,403)
    def test_photo_gallery_validation_visibility_and_csrf(self):
        from .test_catalog import CatalogTests
        self.assertEqual(self.client.post(reverse('catalog-photos',args=[self.one.pk]),{'image':CatalogTests.photo(self),'alt_text':'Side view','display_order':1}).status_code,302)
        photo=ProductPhoto.objects.get();self.assertContains(Client().get(reverse('public-product',args=[self.one.pk])),'Side view')
        self.client.post(reverse('catalog-photo-state',args=[photo.pk]),{'state':'hide'})
        self.assertNotContains(Client().get(reverse('public-product',args=[self.one.pk])),'Side view')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post(reverse('catalog-photo-state',args=[photo.pk]),{'state':'restore'}).status_code,403)
    def test_variant_price_and_dimensions_are_validated(self):
        url=reverse('catalog-product-edit',args=[self.one.pk])
        data={'name':'Bad dimension','sku':self.one.sku,'family':self.family.pk,'color':'Gold','size':'Narrow','catalog_category':self.one.catalog_category_id,'category':'frame','price':'1000.00','reorder_minimum':0,'target_stock':0,'published':'on','lens_width':'-1'}
        self.assertEqual(self.client.post(url,data).status_code,200)
        self.one.refresh_from_db();self.assertEqual(self.one.name,'Round Gold')
