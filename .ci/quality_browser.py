"""Browser smoke checks of an entirely local LiveServerTestCase using fictional test accounts."""
import uuid
import json
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.contrib.auth.hashers import make_password
from clinic.models import User,Product
from playwright.sync_api import sync_playwright


class BrowserQuality(StaticLiveServerTestCase):
    def test_interfaces(self):
        pw=uuid.uuid4().hex
        hashed=make_password(pw)
        for role in ['customer','staff','owner']:
            User.objects.create(username=role,email=role+'@example.invalid',password=hashed,role=role)
        Product.objects.create(name='Sample frames',sku='QA-1',category='frame',stock_quantity=1,
                               price=100,reorder_minimum=2,target_stock=5)
        groups={'customer':['/account/','/eyewear/','/appointments/book/','/account/profile/'],
                'staff':['/clinic/','/clinic/products/','/clinic/reservations/','/clinic/sales/new/'],
                'owner':['/clinic/setup/','/clinic/inventory/review/','/clinic/prescriptions/setup/','/clinic/reports/']}
        with sync_playwright() as driver:
            for engine in ('chromium','firefox','webkit'):
                try:
                    browser=getattr(driver,engine).launch()
                except Exception as exc:
                    print('UNAVAILABLE',engine,type(exc).__name__)
                    continue
                print('ENGINE',engine,browser.version,flush=True)
                for width in [390,1366]:
                    for role,paths in groups.items():
                        page=browser.new_page(viewport={'width':width,'height':844})
                        page.set_default_timeout(5500)
                        errors=[]
                        page.on('pageerror',lambda e:errors.append(type(e).__name__))
                        result={'engine':engine,'width':width,'role':role,'pages':[]}
                        try:
                            if role=='customer':
                                page.goto(self.live_server_url+'/')
                                result['portal_hidden']=page.locator('a[href="/clinic/login/"]').count()==0
                                page.goto(self.live_server_url+'/register/')
                                phone=page.locator('input[name=phone]')
                                phone.press_sequentially('09A1234567899')
                                result['phone']=phone.input_value()=='09123456789'
                            page.goto(self.live_server_url+('/login/' if role=='customer' else '/clinic/login/'))
                            page.locator('[name=email]').fill(role+'@example.invalid')
                            page.locator('[name=password]').fill(pw)
                            page.locator('[name=password]').press('Enter')
                            page.wait_for_url(self.live_server_url+('/account/' if role=='customer' else '/clinic/'))
                            result['login']=True
                            for path in paths:
                                r=page.goto(self.live_server_url+path)
                                page.wait_for_load_state('load')
                                extra=page.evaluate('document.documentElement.scrollWidth-document.documentElement.clientWidth')
                                result['pages'].append([path,r.status,page.url==self.live_server_url+path,extra])
                                if path=='/clinic/products/':
                                    menu=page.locator('details[data-workspace-menu]')
                                    if width==390:
                                        menu.locator('summary').click()
                                    result['menu']=menu.locator('a[href="/clinic/reservations/"]').is_visible()
                        except Exception as exc:
                            result['exception']=type(exc).__name__
                        finally:
                            result['errors']=len(errors)
                            print('BROWSER '+json.dumps(result,separators=(',',':')),flush=True)
                            page.close()
                browser.close()
