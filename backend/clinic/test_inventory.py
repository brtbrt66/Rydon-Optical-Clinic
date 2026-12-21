from datetime import datetime, time, timedelta
import json
from unittest.mock import patch
import uuid

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command, CommandError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from . import holds, inventory_review as review, services
from .models import (AcceptanceCheck, DurationApproval, InventoryDecision, InventoryReview,
                     Product, StockHold, User)
from .opening_stock import COLUMNS
from .serializers import ProductPublicSerializer


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'], GEMINI_API_KEY='')
class InventoryTests(TestCase):
    def setUp(self):
        self.owner, self.staff, self.buyer, self.other = [
            User.objects.create_user(username=name, email=name+'@example.invalid', role=role)
            for name, role in [('optician','owner'),('staff','staff'),('buyer','customer'),('other','customer')]]
        self.p = Product.objects.create(sku='PrivateSKU', name='PrivateName', category='frame',
                                        price=100, stock_quantity=3, reorder_minimum=1, target_stock=5)
        self.client.force_login(self.owner)

    def reserve(self, qty=2, key=None):
        return holds.reserve(actor=self.staff, product_id=self.p.pk, customer=self.buyer,
                             quantity=qty, submission_key=key or uuid.uuid4())

    def order(self, buyer, qty, key=None):
        return services.create_order(customer=buyer, item_data=[dict(product_id=self.p.pk, quantity=qty)],
                                     actor=self.staff, submission_key=key or uuid.uuid4())

    def balance(self, on_hand, reserved):
        self.p.refresh_from_db()
        self.assertEqual((self.p.stock_quantity, self.p.reserved_quantity, self.p.available_quantity),
                         (on_hand, reserved, on_hand-reserved))
        self.assertEqual(sum(h.remaining for h in self.p.holds.all()), reserved)

    def test_hold_protects_stock_and_adjustments(self):
        self.reserve()
        with self.assertRaises(ValidationError):
            self.reserve()
        with self.assertRaises(ValidationError):
            self.order(self.other,2)
        with self.assertRaises(ValidationError):
            services.change_stock(product_id=self.p.pk, delta=-2, reason='adjustment', actor=self.staff)
        self.order(self.other,1)
        self.balance(2,2)
        self.assertEqual(ProductPublicSerializer(self.p).data['availability'],'out_of_stock')
        self.assertNotContains(Client().get('/eyewear/?available=on'), self.p.name)
        self.assertContains(Client().get('/'), 'Out of stock')

    def test_partial_use_then_release(self):
        h = self.reserve()
        self.order(self.buyer,1)
        self.balance(2,1)
        holds.release(actor=self.owner, product_id=self.p.pk, hold_id=h.pk)
        self.balance(2,0)
        with self.assertRaises(ValidationError):
            holds.release(actor=self.staff, product_id=self.p.pk, hold_id=h.pk)

    def test_fifo_and_replay(self):
        key = uuid.uuid4()
        h = self.reserve(1,key)
        self.assertEqual(self.reserve(1,key),h)
        self.reserve(2)
        sale = self.order(self.buyer,2,key)
        self.assertEqual(self.order(self.buyer,2,key),sale)
        self.balance(1,1)
        self.assertEqual(h.uses.get().order_id, sale.pk)
        self.assertEqual(sale.hold_uses.count(),2)

    def test_customer_cannot_reserve_or_read_holds(self):
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(reverse('stock-holds')).status_code,403)
        with self.assertRaises(PermissionDenied):
            holds.reserve(actor=self.buyer, product_id=self.p.pk, customer=self.buyer,
                          quantity=1, submission_key=uuid.uuid4())

    def test_made_to_order_excluded(self):
        Product.objects.filter(pk=self.p.pk).update(category='prescription_lens')
        with self.assertRaises(ValidationError):
            self.reserve(1)
        self.assertEqual(review.candidates(),[])

    def test_staff_holds_and_release(self):
        self.client.force_login(self.staff)
        url = reverse('product-holds',args=[self.p.pk])
        self.assertContains(self.client.get(url),'Reserve units')
        self.assertEqual(self.client.post(url,dict(customer=self.buyer.pk,quantity=2,submission_key=uuid.uuid4())).status_code,302)
        self.assertContains(self.client.get(reverse('stock-holds')),'Release 2')
        self.client.post(reverse('release-hold',args=[self.p.pk,StockHold.objects.get().pk]))
        self.balance(3,0)
        self.assertContains(self.client.get(url+'?history=1'),'Released by')

    def test_low_stock_counts_and_review(self):
        self.reserve()
        self.assertContains(self.client.get('/clinic/products/?status=low'),self.p.name)
        self.assertEqual(review.candidates()[0]['gap'],4)
        self.assertEqual(self.client.post(reverse('inventory-review'),{'action':'local'}).status_code,302)
        self.assertContains(self.client.get(reverse('inventory-review')), 'Consider 4 units')
        item = InventoryReview.objects.get()
        self.client.post(reverse('review-detail',args=[item.pk]),{'product':self.p.pk,'action':'dismiss'})
        self.assertEqual(item.decisions.get().action,'dismiss')
        self.balance(3,2)

    def test_review_needs_real_target(self):
        Product.objects.filter(pk=self.p.pk).update(target_stock=0,reorder_minimum=0)
        self.assertEqual(review.candidates(),[])
        with self.assertRaises(ValidationError):
            review.generate(actor=self.owner)

    @patch('clinic.inventory_review.http.client.HTTPSConnection')
    def test_no_key_never_calls_provider(self, client):
        self.reserve()
        self.assertEqual(review.generate(actor=self.owner,use_gemini=True).source,'local')
        client.assert_not_called()

    def reply(self, client, ranking):
        response = client.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({'candidates':[{'finishReason':'STOP','content':{
            'parts':[{'text':json.dumps({'ranking':ranking})}]}}]}).encode()

    @override_settings(GEMINI_API_KEY='dummy')
    @patch('clinic.inventory_review.http.client.HTTPSConnection')
    def test_gemini_allowlist_and_verified_explanations(self, client):
        self.reserve()
        Product.objects.create(sku='OtherSKU', name='Lens', category='contact_lens', price=10,
                               stock_quantity=9, target_stock=4)
        self.reply(client,[{'index':1,'reason':'excess'},{'index':0,'reason':'held'}])
        result = review.generate(actor=self.owner,use_gemini=True)
        self.assertEqual(result.source,'gemini')
        self.assertEqual(result.rows[0]['sku'],'OtherSKU')
        self.assertEqual(result.rows[1]['explanation'],'2 of 3 units are reserved.')
        method, url, body, headers = client.return_value.request.call_args.args
        self.assertEqual(headers['x-goog-api-key'],'dummy')
        for forbidden in ('dummy',self.p.sku,self.p.name,'OtherSKU',self.buyer.email,'product_id','customer'):
            self.assertNotIn(forbidden, url+body)
        self.balance(3,2)

    @override_settings(GEMINI_API_KEY='dummy')
    @patch('clinic.inventory_review.http.client.HTTPSConnection')
    def test_invalid_reasons_indexes_and_timeout_use_local_facts(self, client):
        self.reserve()
        for output in ([],[{'index':0,'reason':'depleted'}],[{'index':-1,'reason':'held'}]):
            self.reply(client,output)
            self.assertEqual(review.generate(actor=self.owner,use_gemini=True).source,'fallback')
        client.return_value.request.side_effect=TimeoutError()
        self.assertEqual(review.generate(actor=self.owner,use_gemini=True).source,'fallback')

    def test_override_and_final_decision(self):
        self.reserve()
        item = review.generate(actor=self.owner)
        args = dict(actor=self.owner,review_id=item.pk,product_id=self.p.pk)
        with self.assertRaises(ValidationError):
            review.decide(**args,action='override')
        review.decide(**args,action='override',note='Check physical count first.')
        with self.assertRaises(ValidationError):
            review.decide(**args,action='accept')
        self.assertEqual(InventoryDecision.objects.count(),1)
        self.balance(3,2)

    def test_stale_reviews_blocked(self):
        self.reserve()
        item = review.generate(actor=self.owner)
        self.order(self.other,1)
        with self.assertRaises(ValidationError):
            review.decide(actor=self.owner, review_id=item.pk, product_id=self.p.pk, action='accept')

    def test_staff_denied_configuration_and_review(self):
        self.client.force_login(self.staff)
        for url in ['clinic-setup','opening-import','inventory-review']:
            self.assertEqual(self.client.get(reverse(url)).status_code,403)
            self.assertEqual(self.client.post(reverse(url),{}).status_code,403)
        with self.assertRaises(PermissionDenied):
            review.generate(actor=self.staff)

    def test_csrf(self):
        client=Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        for url in ['clinic-setup','opening-import','inventory-review']:
            self.assertEqual(client.post(reverse(url),{}).status_code,403)

    def test_approval_changes_both_booking_channels(self):
        url=reverse('clinic-setup')
        self.assertContains(self.client.get(url),'Pending owner approval')
        data=dict(action='duration',minutes=30)
        self.client.post(url,data)
        self.assertFalse(DurationApproval.objects.exists())
        day=timezone.localdate()+timedelta(days=3)
        start=timezone.make_aware(datetime.combine(day,time(17,30)))
        self.assertNotIn(start,services.available_slots(day,'eye_exam'))
        self.client.post(url,dict(data,confirmed='on'))
        self.assertIn(start,services.available_slots(day,'eye_exam'))
        self.assertIn(start.isoformat(),self.client.get('/api/appointments/availability/',
                      {'date':day.isoformat(),'service':'eye_exam'}).json()['available_starts'])
        visit=services.create_appointment(customer=self.buyer,service='eye_exam',start=start,actor=self.buyer)
        self.assertEqual(visit.ends_at-start,timedelta(minutes=30))

    def test_uat_evidence_requires_attestation(self):
        url=reverse('clinic-setup')
        data=dict(action='test',task='stock',result='fail',version='ci',observation='Synthetic discrepancy')
        self.client.post(url,data)
        self.assertFalse(AcceptanceCheck.objects.exists())
        self.client.post(url,dict(data,confirmed='on'))
        self.assertEqual(AcceptanceCheck.objects.get().actor,self.owner)
        self.assertContains(self.client.get(url),'Synthetic discrepancy')

    def preview(self, rows):
        content=(','.join(COLUMNS)+'\n'+rows).encode()
        return self.client.post(reverse('opening-import'),{'file':SimpleUploadedFile('stock.csv',content)})

    def test_import_preview_and_confirmation(self):
        url=reverse('opening-import')
        self.assertContains(self.client.get(url+'?template=1'),','.join(COLUMNS))
        result=self.preview('NEW1,Test,frame,500,5,1,7\nNEW2,Lenses,prescription_lens,100,0,0,0')
        token=result.context['token']
        self.assertTrue(token)
        self.client.post(url,{'preview':token+'x','confirm':'yes'})
        self.assertEqual(Product.objects.count(),1)
        self.assertEqual(self.client.post(url,{'preview':token,'confirm':'yes'}).status_code,302)
        p=Product.objects.get(sku='NEW1')
        self.assertFalse(p.published)
        self.assertEqual(p.movements.get().balance_after,5)
        self.assertEqual(Product.objects.get(sku='NEW2').stock_quantity,0)

    def test_import_rejects_duplicates_invalid_stock_and_thresholds(self):
        for rows in ['X,A,frame,50,2,0,3\nx,B,frame,10,1,0,3','X,A,frame,1,1,5,4',
                     'X,A,frame,1,-1,0,2','X,B,prescription_lens,100,1,0,0']:
            self.assertFalse(self.preview(rows).context['token'])
        self.assertEqual(Product.objects.count(),1)

    def test_conflict_rolls_back_entire_import(self):
        token=self.preview('A1,A,frame,50,2,0,3\nB2,B,frame,10,1,0,3').context['token']
        Product.objects.create(sku='B2',name='Conflict',category='frame',price=50)
        self.client.post(reverse('opening-import'),{'preview':token,'confirm':'yes'})
        self.assertFalse(Product.objects.filter(sku='A1').exists())


class OwnerInitTests(TestCase):
    def test_init_owner_and_sign_in(self):
        email='setup@example.invalid'
        with patch('getpass.getpass', return_value='TemporaryTestOnly!1739'):
            call_command('init_owner',email)
            with self.assertRaises(CommandError):
                call_command('init_owner','later@example.invalid')
        owner=User.objects.get()
        self.assertFalse(owner.is_superuser)
        self.assertEqual(owner.role,'owner')
        self.assertEqual(self.client.post('/clinic/login/', {'email':email,'password':'TemporaryTestOnly!1739'}).status_code,302)
        self.assertContains(self.client.get(reverse('clinic-setup')),email)
