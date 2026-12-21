"""Isolated multi-role browser transactions. Synthetic fixtures, no external payment or model."""
import json
import uuid
from datetime import timedelta
from django.contrib.auth.hashers import make_password
from django.test import LiveServerTestCase, override_settings
from django.utils import timezone
from playwright.sync_api import sync_playwright
from clinic.models import (User, Order, Appointment, Prescription, Product, InventoryDecision,
                           Payment, StockHold, StockMovement, ProductCategory)


@override_settings(GEMINI_API_KEY='')
class ClinicJourney(LiveServerTestCase):
    def test_chromium(self): self.journey('chromium',1366)
    def test_firefox(self): self.journey('firefox',1366)
    def test_webkit(self): self.journey('webkit',390)

    def journey(self,engine,width):
        password=uuid.uuid4().hex
        hashed=make_password(password)
        for role in ['staff','owner']:
            User.objects.create(username=role,email=role+'@example.invalid',role=role,password=hashed,
                                first_name='Sample',last_name=role)
        ProductCategory.objects.get_or_create(name='Frames')
        day=(timezone.localdate()+timedelta(days=4)).isoformat()
        base=self.live_server_url
        milestones=[]
        errors=[]
        def step(name):
            self.step=name
        def finish():
            milestones.append(self.step)
        def go(page,path):
            response=page.goto(base+path)
            self.assertEqual(response.status,200)
            self.assertEqual(page.url,base+path)
        def fill(page,**fields):
            for k,v in fields.items():
                page.locator('[name="'+k+'"]').fill(v)
        def click(page,selector='button[data-commit]'):
            with page.expect_navigation(wait_until='load'):
                page.locator(selector).click()
            self.assertFalse(page.locator('.errorlist:visible').count())
        def text(page,part):
            self.assertIn(part,page.locator('body').inner_text())
        def login(page,role):
            go(page,'/login/' if role=='buyer' else '/clinic/login/')
            fill(page,email=role+'@example.invalid',password=password)
            click(page,'form.account-form button[type=submit]')
            self.assertEqual(page.url,base+('/account/' if role=='buyer' else '/clinic/'))
        def option(page,field,needle):
            select=page.locator('select[name="'+field+'"]')
            chosen=select.locator('option').filter(has_text=needle).first
            value=chosen.get_attribute('value')
            select.select_option(value)
            return value
        def status(page,value):
            click(page,'form:has(input[name=status][value='+value+']) button')
            page.locator('.status-'+value).wait_for()
        def book(page,slot):
            go(page,'/appointments/book/')
            page.locator('input[name=date]').fill(day)
            page.locator('select[name=time]').select_option(slot)
            click(page)
            page.locator('.status-pending').wait_for()
            return page.url.split('/')[-2]
        step('launch')
        try:
            with sync_playwright() as driver:
                browser=getattr(driver,engine).launch()
                customer,staff,owner=[browser.new_page(viewport={'width':width,'height':844}) for i in range(3)]
                for page in [customer,staff,owner]:
                    page.set_default_timeout(7000)
                    page.on('dialog',lambda d:d.accept())
                    page.on('pageerror',lambda err:errors.append(type(err).__name__))
                step('registration and three role logins')
                go(customer,'/register/')
                fill(customer,first_name='Test',last_name='Buyer',email='buyer@example.invalid',phone='09123456789',
                     password1=password,password2=password)
                click(customer,'form.account-form button[type=submit]')
                self.assertEqual(customer.url,base+'/account/')
                click(customer,'form[action="/logout/"] button')
                for page,role in [(customer,'buyer'),(staff,'staff'),(owner,'owner')]:
                    login(page,role)
                finish()
                step('customer record creation and edit')
                go(staff,'/clinic/customers/add/')
                fill(staff,first_name='Walk',last_name='In',email='record@example.invalid',notes='QA staff note')
                click(staff)
                self.assertTrue(staff.url.split('/')[-2].isdigit())
                go(staff,staff.url[len(base):]+'edit/')
                fill(staff,first_name='Revised')
                click(staff)
                text(staff,'Revised')
                finish()
                step('catalog publication and search')
                go(owner,'/clinic/products/add/')
                option(owner,'catalog_category','Frames')
                owner.locator('select[name=category]').select_option('frame')
                fill(owner,name='Round QA frame',sku='QA100',color='Brown',size='S',price='1200',
                     initial_stock='2',reorder_minimum='2',target_stock='8')
                owner.locator('[name=published]').check()
                click(owner)
                text(owner,'QA100')
                go(customer,'/eyewear/')
                fill(customer,q='Round QA')
                click(customer,'form.catalog-filter-form button')
                text(customer,'Round QA frame')
                finish()
                step('stock receipt and adjustment')
                go(staff,'/clinic/products/')
                link=staff.locator('a[href$="/stock/"]').first.get_attribute('href')
                go(staff,link)
                for reason,delta,qty in [('receipt','2','4'),('adjustment','-1','3')]:
                    staff.locator('[name=reason]').select_option(reason)
                    fill(staff,delta=delta)
                    click(staff)
                    text(staff,qty+' on hand')
                finish()
                step('book, confirm, reschedule and cancel')
                appt=book(customer,'09:00')
                detail='/appointments/'+appt+'/'
                go(staff,detail)
                status(staff,'confirmed')
                go(customer,detail+'reschedule/')
                customer.locator('select[name=time]').select_option('11:00')
                click(customer)
                go(staff,detail)
                click(staff,'button[value=approve]')
                self.assertIn('11:00',staff.locator('.appointment-time').inner_text())
                go(customer,detail+'cancel/')
                click(customer)
                go(staff,detail)
                click(staff,'button[value=approve]')
                go(customer,detail)
                customer.locator('.status-cancelled').wait_for()
                finish()
                step('complete second exam')
                exam=book(customer,'13:00')
                go(staff,'/appointments/'+exam+'/')
                for state in ['confirmed','checked_in','completed']:
                    status(staff,state)
                finish()
                step('approve prescription template')
                go(owner,'/clinic/prescriptions/setup/')
                owner.locator('input[name=confirmed]').check()
                click(owner)
                self.assertEqual(owner.url,base+'/clinic/prescriptions/')
                finish()
                step('draft, finalize and retrieve prescription')
                go(owner,'/clinic/prescriptions/exam/'+exam+'/edit/')
                fill(owner,lens_type='Demo lenses',od_sph='0.00')
                click(owner)
                rx=owner.url.split('/')[-2]
                owner.locator('[name=confirm]').check()
                click(owner)
                go(customer,'/account/prescriptions/'+rx+'/')
                text(customer,'Demo lenses')
                go(staff,'/clinic/prescriptions/'+rx+'/')
                text(staff,'Demo lenses')
                finish()
                step('reserve customer stock')
                go(staff,link.replace('/stock/','/holds/'))
                buyer=option(staff,'customer','buyer@example.invalid')
                click(staff)
                text(staff,'1 of 1')
                finish()
                step('sale review and confirmation')
                go(staff,'/clinic/sales/new/')
                staff.locator('[name=customer]').select_option(buyer)
                staff.locator('[name=prescription]').select_option(rx)
                option(staff,'items-0-product','QA100')
                click(staff)
                text(staff,'1200.00')
                click(staff)
                sale=staff.url.split('/')[-2]
                text(staff,'Record payment')
                finish()
                step('partial cash and GCash balance')
                fill(staff,amount='500',cash_tendered='600')
                click(staff,'[data-payment-form] button')
                staff.locator('[name=method]').select_option('gcash')
                fill(staff,amount='700',gcash_reference='DEMO001')
                click(staff,'[data-payment-form] button')
                text(staff,'fully paid')
                finish()
                step('pickup and customer receipt')
                for state in ['preparing','ready','released']:
                    click(staff,'form:has(input[name=status][value='+state+']) button')
                go(customer,'/account/orders/'+sale+'/')
                text(customer,'Released')
                text(customer,'DEMO001')
                self.assertEqual(customer.locator('a[href*="/payments/"]').count(),2)
                customer.locator('a[href*="/payments/"]').first.click()
                text(customer,'Payment record')
                finish()
                step('owner review and decision')
                go(owner,'/clinic/inventory/review/')
                click(owner,'button[value=local]')
                text(owner,'Consider 6 units')
                click(owner,'button[value=accept]')
                text(owner,'Decision recorded')
                finish()
                step('reports and CSV download')
                go(owner,'/clinic/')
                owner.locator('a[href="/clinic/reports/"]').first.click()
                text(owner,'1200.00')
                with owner.expect_download() as dl:
                    owner.get_by_text('Export CSV').click()
                csv=dl.value.path().read_text()
                self.assertIn('1200',csv)
                self.assertNotIn('buyer@example.invalid',csv)
                finish()
                browser.close()
            step('ledger reconciliation')
            self.assertEqual(StockHold.objects.get().remaining,0)
            self.assertEqual(Product.objects.get().stock_quantity,2)
            self.assertEqual(StockMovement.objects.filter(reason='sale').count(),1)
            self.assertEqual(Payment.objects.count(),2)
            self.assertEqual(Order.objects.get().balance,0)
            self.assertEqual(InventoryDecision.objects.get().action,'accept')
            self.assertIsNotNone(Prescription.objects.get().finalized_at)
            self.assertCountEqual(Appointment.objects.values_list('status',flat=True),['completed','cancelled'])
            self.assertFalse(errors)
            finish()
        finally:
            print('JOURNEY '+json.dumps(dict(engine=engine,width=width,passed=milestones,stage=self.step,
                                            errors=errors)),flush=True)
