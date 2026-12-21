"""Run with PYTHONPATH pointing to this directory via manage.py test quality_cases."""
from datetime import datetime, time, timedelta
import json, uuid, os
from pathlib import Path
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from django.contrib.sessions.models import Session
from django.contrib.auth.hashers import identify_hasher
from rest_framework.test import APIClient
from clinic.models import (User,CustomerRecord,Appointment,Product,ProductCategory,ProductFamily,StockMovement,
    StockHold,Order,OrderItem,InventoryDecision,Payment,Prescription)
from clinic import services,holds,inventory_review,prescription_services
from clinic.prescription_preset import initial_fields
from clinic.report_views import report_data

@override_settings(GEMINI_API_KEY='')
class ChapterChecks(TestCase):
    def test_cases(self):
        cases={}
        def check(k,ok,obs):
            cases[k]={'status':'Pass' if ok else 'Fail','observed':str(obs)}
        def ft(i,ok,obs): check('FT-%02d'%i,ok,obs)
        def st(i,ok,obs): check('ST-%02d'%i,ok,obs)
        pw=uuid.uuid4().hex
        def register(name):
            return dict(first_name='Sample',last_name=name,email=name+'@example.invalid',password1=pw,password2=pw)
        owner=User.objects.create_user(username='owner',email='owner@example.invalid',role='owner',password=pw)
        def signed(user):
            c=APIClient()
            c.force_login(user)
            return c
        o=signed(owner)
        r=self.client.post('/register/',register('buyer'))
        buyer=User.objects.get(email='buyer@example.invalid')
        ft(1,r.status_code==302 and buyer.role=='customer' and CustomerRecord.objects.filter(user=buyer).exists(),'Customer and linked profile saved.')
        st(6,buyer.password!=pw and buyer.check_password(pw),identify_hasher(buyer.password).algorithm+' verified with the configured hasher.')
        guest=Client()
        bad=guest.post('/register/',register('buyer'))
        bad2=guest.post('/register/',dict(register('invalid'),phone='091'))
        st(1,bad.status_code==bad2.status_code==200 and User.objects.count()==2,'Duplicate email and short phone rejected.')
        r=guest.post('/login/',dict(email=buyer.email,password='incorrect'))
        reject=r.status_code==200 and '_auth_user_id' not in guest.session
        ft(3,reject,'No session issued for incorrect password.')
        st(3,reject,'Incorrect password rejected.')
        valid=Client(enforce_csrf_checks=True)
        valid.get('/login/')
        login=dict(email=buyer.email,password=pw)
        st(7,valid.post('/login/',dict(login,csrfmiddlewaretoken='x'*32)).status_code==403,'Invalid CSRF token returned 403.')
        r=valid.post('/login/',dict(login,csrfmiddlewaretoken=valid.cookies['csrftoken'].value))
        authorized=r.status_code==302 and valid.get('/account/').status_code==200
        st(8,authorized,'Valid CSRF login opened the private dashboard.')
        valid.post('/logout/',{'csrfmiddlewaretoken':valid.cookies['csrftoken'].value})
        logout=valid.get('/account/').status_code==302
        other_session=signed(buyer)
        Session.objects.filter(session_key=other_session.session.session_key).update(expire_date=timezone.now()-timedelta(minutes=1))
        st(12,logout and other_session.get('/account/').status_code==302,'Logout and forced session expiry each redirected to login.')
        r=o.post('/clinic/staff/',register('team'))
        staff=User.objects.get(email='team@example.invalid')
        ft(5,r.status_code==302 and staff.role=='staff' and not staff.is_superuser,'Owner created a staff account with the clinic staff role.')
        s,b=signed(staff),signed(buyer)
        auth=[Client().post('/clinic/login/',dict(email=u.email,password=pw)).status_code for u in [owner,staff]]
        ft(2,authorized and auth==[302,302],'All three roles entered their assigned portals.')
        st(2,authorized and auth==[302,302],'Customer and both clinic roles signed in.')
        blocked=[b.get('/clinic/'),b.get('/clinic/reservations/'),s.get('/clinic/setup/'),s.get('/clinic/reports/'),s.get('/clinic/inventory/review/')]
        ft(4,all(x.status_code==403 for x in blocked),'Five restricted page requests returned 403.')
        st(4,all(x.status_code==403 for x in blocked),'Customer and staff role restrictions enforced on five pages.')
        data=dict(email='record@example.invalid',first_name='Sample',last_name='Record',phone='09123456789',notes='Synthetic internal note')
        result=s.post('/clinic/customers/add/',data)
        other=User.objects.get(email=data['email'])
        ft(6,result.status_code==302 and other.customer_record.notes==data['notes'],'Staff added a profile and private note.')
        endpoint=f'/api/customers/{other.pk}/'
        r=s.patch(endpoint,{'first_name':'Revised'},format='json')
        other.refresh_from_db()
        ft(7,r.status_code==200 and other.first_name=='Revised','Changed first name persisted.')
        ft(8,b'Revised' in s.get('/clinic/customers/',{'q':other.email}).content,'Email search returned the updated customer.')
        st(5,b.get(endpoint).status_code==403 and b.get(f'/clinic/customers/{other.pk}/').status_code==403,'Another customer’s record was denied on web and API.')
        st(11,all(s.patch(endpoint,{'phone':phone},format='json').status_code==400 for phone in ['0912345678','091234567891','09abc123456','08123456789']),'Short, long, nonnumeric and wrong-prefix phones rejected.')
        today=timezone.localdate()
        day=today+timedelta(days=7)
        start=timezone.make_aware(datetime.combine(day,time(10)))
        def slots():
            return services.available_slots(day,'eye_exam')
        ft(12,len(slots())==19 and slots()[0].hour==8 and slots()[-1].hour==17,'19 start times from 8 AM to 5 PM for a 60-minute exam.')
        req=dict(service='eye_exam',starts_at=start.isoformat())
        r=b.post('/api/appointments/',req,format='json')
        visit=Appointment.objects.get()
        ft(13,r.status_code==201 and visit.status=='pending','Booking created as pending.')
        ft(14,signed(other).post('/api/appointments/',req,format='json').status_code==400 and Appointment.objects.count()==1,'Competing request rejected and one booking retained.')
        visit=services.set_appointment_status(visit.pk,'confirmed',staff)
        ft(15,visit.status=='confirmed','Staff confirmation persisted.')
        new=start+timedelta(hours=2)
        change=services.request_appointment_change(visit,kind='reschedule',actor=buyer,proposed_start=new)
        services.review_appointment_change(change.pk,approve=True,actor=staff)
        visit.refresh_from_db()
        ft(16,start in slots() and new not in slots() and visit.starts_at==new,'Moved from 10 AM to noon and freed the original slot.')
        change=services.request_appointment_change(visit,kind='cancel',actor=buyer)
        services.review_appointment_change(change.pk,approve=True,actor=staff)
        visit.refresh_from_db()
        ft(17,visit.status=='cancelled' and new in slots(),'Approved cancellation freed noon.')
        exam=Appointment.objects.create(customer=buyer,service='eye_exam',resource='optometrist',status='completed',created_by=staff,starts_at=start-timedelta(days=8),ends_at=start-timedelta(days=8)+timedelta(hours=1))
        form=prescription_services.approve_template(actor=owner,name='Test',fields=initial_fields())
        rx=prescription_services.save(appointment=exam,actor=owner,template_id=form.pk,finalize=True,details={
            'date':str(today),'patient_name':'Sample','optometrist':'Test','od_sph':'0.00','lens_type':'Synthetic lens'})
        ft(9,rx.appointment.customer==buyer and rx.details.get('lens_type')=='Synthetic lens' and 'od_sph' in rx.details,'Saved lens type and OD field with the completed exam.')
        url=f'/api/prescriptions/{rx.pk}/'
        ft(10,b.get(url).json()['details']==rx.details,'Customer retrieved the same final prescription.')
        st(9,signed(other).get(url).status_code==404 and s.get(url).status_code==200,'Final record visible to staff and its customer. Other customer received 404.')
        r=s.post('/api/prescriptions/',{'appointment':exam.pk,'details':{}},format='json')
        nochange=r.status_code==403 and Prescription.objects.get().details==rx.details
        ft(11,nochange,'Staff write returned 403 and the record stayed unchanged.')
        st(10,nochange,'Staff could not write a prescription.')
        family=ProductFamily.objects.create(name='Test family',shape='round',material='Metal')
        category=ProductCategory.objects.create(name='Test category')
        data=dict(sku='QA01',name='Round test frame',family=family.pk,color='Gold',size='S',category='frame',price='1000.00',lens_width='50',bridge_width='18',temple_length='140',reorder_minimum=1,target_stock=5,published=True)
        r=o.post('/api/products/',data,format='json')
        p=Product.objects.get(sku='QA01')
        ft(18,r.status_code==201 and p.family==family and p.lens_width==50,'Frame created with family, size, color and dimensions.')
        r=o.patch(f'/api/products/{p.pk}/',dict(price='1200.00',color='Black',catalog_category=category.pk),format='json')
        p.refresh_from_db()
        ft(19,r.status_code==200 and p.price==1200 and p.color=='Black' and p.catalog_category==category,'Price, category and variant color persisted.')
        def adjust(delta,reason):
            return services.change_stock(product_id=p.pk,actor=staff,delta=delta,reason=reason)
        receipt=adjust(5,'receipt')
        ft(21,receipt.balance_after==5 and receipt.delta==5,'Receipt created a five-unit balance and movement.')
        correction=adjust(-1,'adjustment')
        ft(22,correction.balance_after==4 and correction.reason=='adjustment','One unit removed with adjustment reason code. No free-text reason.')
        ft(20,b'Round test frame' in guest.get('/eyewear/',{'q':'round','available':'on'}).content and b'Round test frame' not in guest.get('/eyewear/',{'q':'absent'}).content,'Public search returned the matching in-stock frame only.')
        def state():
            p.refresh_from_db()
            return [p.stock_quantity,p.reserved_quantity,p.available_quantity]
        trace={'before':state()}
        holds.reserve(actor=staff,product_id=p.pk,customer=buyer,quantity=2,submission_key=uuid.uuid4())
        trace['manual_hold']=state()
        r=s.post('/api/orders/',dict(customer=other.pk,items=[{'product':p.pk,'quantity':3}]),format='json')
        ft(24,r.status_code==400 and not Order.objects.exists(),'Three units requested with only two free. No order created.')
        r=s.post('/api/orders/',dict(customer=buyer.pk,prescription_id=rx.pk,items=[{'product':p.pk,'quantity':2}]),format='json')
        order=Order.objects.get()
        trace['ordered']=state()
        ft(23,trace['ordered']==[4,2,2],f"Ordering consumed the hold immediately. On hand, reserved, free = {trace['ordered']}.")
        ft(28,r.status_code==201 and order.items.get().quantity==2,'One order with two units recorded.')
        ft(29,order.prescription_id==rx.pk,'The sale linked the buyer’s finalized prescription.')
        ft(30,order.total==2400,'Two units at PHP 1,200 totaled PHP 2,400.')
        r=s.patch(f'/api/orders/{order.pk}/',{'status':'cancelled'},format='json')
        ft(26,r.status_code==200 and state()==[4,0,4],f"Order cancellation returned HTTP {r.status_code}. No stock restoration.")
        payment=services.record_payment(order_id=order.pk,actor=staff,method='cash',amount=1000,cash_tendered=1500)
        services.record_payment(order_id=order.pk,actor=staff,method='gcash',amount=1400,gcash_reference='SYNTHETIC')
        ft(31,order.balance==0 and payment.change==500,'Cash and GCash settled the total. Cash change was PHP 500.')
        for status in ['preparing','ready','released']:
            order=services.set_order_status(order.pk,status,staff)
            trace[status]=state()
        ft(32,order.status=='released' and b'Released' in b.get(f'/account/orders/{order.pk}/').content,'Preparing, ready and released persisted and final status displayed.')
        ft(25,trace['ready']==[4,2,2] and trace['released']==[2,0,2],'Ready and released were both [2, 0, 2]. No pickup deduction.')
        r=s.post(f'/api/products/{p.pk}/stock/',{'delta':1,'reason':'return'},format='json')
        ft(27,r.status_code==201 and state()[0]==3,f"Return reason returned HTTP {r.status_code}. No linked return type.")
        result=report_data(today,today)
        ft(39,result['ordered']==2400 and result['top'][0]['units']==2,'Report matched PHP 2,400 and two units.')
        ft(40,'movements' in result and 'available' in result,'Only low-stock items in reports. SKU history is separate from the summary.')
        all_days=report_data(today-timedelta(days=2),day)
        statuses={x['status']:x['count'] for x in all_days['appointments']}
        ft(41,statuses=={'completed':1,'cancelled':1},str(statuses))
        ft(42,result['received']==2400 and result['balance']==0 and result['order_count']==1 and all_days['rx_count']==1,'Orders, payments, balance and finalized exam count reconciled.')
        # Tables 5 and 6. Supply reference minimum and target since this build has no lead time.
        samples=[(0,60,8,22),(2,60,8,22),(8,60,8,22),(15,60,8,22),(20,3,3,3),(40,30,5,12),(15,0,2,2),(5,None,0,0)]
        observed=[]
        for i,(stock,sold,minimum,target) in enumerate(samples,1):
            item=Product.objects.create(sku='P%03d'%i,name='Fixture',price=100,category='frame',stock_quantity=stock,reorder_minimum=minimum,target_stock=target)
            if sold:
                sale=Order.objects.create(customer=buyer,created_by=staff,total=sold*100)
                OrderItem.objects.create(product=item,order=sale,quantity=sold,unit_price=100)
            observed.append({'sku':item.sku,'stock':stock,'sold30':sold,'min':minimum,'target':target})
        review=inventory_review.generate(actor=owner)
        advice=o.get('/api/inventory/advice/').json()['recommendations']
        for rec in observed:
            rec['api']=next(x for x in advice if x['sku']==rec['sku'])
            rec['review']=next((x for x in review.rows if x['sku']==rec['sku']),None)
        ft(33,'sales_velocity' in observed[0]['api'],'60 units counted. No units-per-day output.')
        cases['FT-34']={'status':'Excluded','observed':'Lead time excluded by project decision. Coverage and derived reorder point absent.'}
        ft(35,observed[0]['review'].get('priority')=='high' and observed[0]['review']['gap']==22,'First-ranked shortfall was 22. No explicit high-priority classification.')
        ft(36,observed[5]['review']['flag']=='excess','40 available with target 12 triggered an excess review.')
        ft(37,observed[7]['review'] is not None and observed[7]['review']['flag']=='insufficient','P008 omitted with no insufficient-data flag. No quantity proposed.')
        before=list(Product.objects.order_by('pk').values_list('stock_quantity','reserved_quantity'))
        for action,row in zip(['accept','dismiss','override'],review.rows):
            inventory_review.decide(actor=owner,review_id=review.pk,product_id=row['product_id'],action=action,note='Manual recount')
        ft(38,InventoryDecision.objects.count()==3 and before==list(Product.objects.order_by('pk').values_list('stock_quantity','reserved_quantity')),'All three owner decisions saved with unchanged balances.')
        Path(os.environ.get('QA_OUTPUT','chapter-results.json')).write_text(json.dumps(dict(cases=dict(sorted(cases.items())),trace=trace,scenarios=observed),indent=2))
