"""Isolated Django test database only. Report timing misses separately from request errors."""
import json
import math
import statistics
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier
from time import perf_counter

from django.contrib.auth.hashers import make_password
from django.db import connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone
from clinic.models import (User, Product, CustomerRecord, Appointment, Prescription, Order,
                           StockMovement, InventoryReview, OrderItem)
from clinic import prescription_services


@override_settings(GEMINI_API_KEY='')
class Workload(TransactionTestCase):
    def setUp(self):
        self.password = uuid.uuid4().hex
        hashed = make_password(self.password)
        def account(name, role):
            return User.objects.create(email=name+'@example.invalid', username=name, role=role,
                                       first_name='Synthetic', last_name=name, password=hashed)
        self.users = [account(f'patient{i}', 'customer') for i in range(20)]
        self.staff = [account(f'team{i}', 'staff') for i in range(20)]
        self.owner = account('optometrist','owner')
        CustomerRecord.objects.bulk_create([CustomerRecord(user=u) for u in self.users])
        Product.objects.bulk_create([Product(sku=f'QA-{i:03}', name=f'Synthetic frame {i:03}', category='frame',
                                            price=100, stock_quantity=100 if i < 80 else 2,
                                            reorder_minimum=3, target_stock=12) for i in range(100)])
        self.products = list(Product.objects.order_by('sku'))
        start = timezone.make_aware(datetime.combine(timezone.localdate()-timedelta(days=2),time(10)))
        template = prescription_services.approve_template(actor=self.owner,name='Test form',fields=[
            {'key':'lens','label':'Lens','kind':'text','required':True}])
        self.rx=[]
        for i, user in enumerate(self.users):
            visit = Appointment.objects.create(customer=user, service='eye_exam', resource='optometrist',
                starts_at=start, ends_at=start+timedelta(hours=1), created_by=self.owner, status='completed')
            start-=timedelta(days=1)
            self.rx.append(prescription_services.save(actor=self.owner, appointment=visit, finalize=True,
                           details={'lens':'Demo only'}, template_id=template.pk))
            order=Order.objects.create(customer=user, total=100, created_by=self.staff[i])
            OrderItem.objects.create(order=order,product=self.products[i],quantity=1,unit_price=100)
        self.clients=[]
        for i in range(20):
            row=[]
            for u in [self.users[i], self.staff[i], self.owner, None]:
                client=Client(raise_request_exception=False,REMOTE_ADDR=f'192.0.2.{i+1}')
                if u:
                    client.force_login(u)
                row.append(client)
            self.clients.append(row)

    def run_work(self,n):
        def actions(i):
            patient, staff, owner, guest=self.clients[i]
            u,p=self.users[i],self.products[i]
            day=timezone.localdate()+timedelta(days=2+i)
            return [
              (guest.post,'/login/',dict(email=u.email,password=self.password),302,'/account/'),
              (patient.get,'/eyewear/',{},200,'Synthetic frame'),
              (staff.get,f'/clinic/customers/{u.pk}/',{},200,u.email),
              (patient.post,'/api/appointments/',dict(service='eye_exam',starts_at=day.isoformat()+'T10:00:00+08:00'),201,'pending'),
              (patient.get,f'/account/prescriptions/{self.rx[i].pk}/',{},200,'Demo only'),
              (staff.post,f'/api/products/{p.pk}/stock/',dict(delta=1,reason='receipt'),201,'receipt'),
              (staff.post,'/api/orders/',dict(customer=u.pk,items=[dict(product=p.pk,quantity=1)]),201,'100.00'),
              (staff.get,'/clinic/',{},200,'CLINIC OVERVIEW'),
              (owner.post,'/clinic/inventory/review/',dict(action='local',batch=1),302,'/clinic/inventory/review/'),
              (owner.get,'/clinic/reports/',{},200,'Payments over time'),
            ]
        cases=[actions(i) for i in range(20)]
        for op in range(10):
            values=[]
            with ThreadPoolExecutor(max_workers=n) as pool:
                for start in range(0,20,n):
                    gate=Barrier(n)
                    def worker(i):
                        fn,url,data,status,marker=cases[i][op]
                        kwargs={'content_type':'application/json'} if url.startswith('/api/') else {}
                        gate.wait(timeout=45)
                        before=perf_counter()
                        try:
                            r=fn(url,data,**kwargs)
                            ms=(perf_counter()-before)*1000
                            match=marker in (r.get('Location','') if status==302 else r.content.decode())
                            return (r.status_code,round(ms,2),int(r.status_code==status and match))
                        finally:
                            connections.close_all()
                    values.extend(pool.map(worker,range(start,start+n)))
            timings=[t for status,t,ok in values]
            target=5000 if op>=8 else 2000
            print('METRIC '+json.dumps(dict(users=n,operation=op+1,mean=round(statistics.mean(timings),2),
                  p95=sorted(timings)[18],ok=sum(ok for _,_,ok in values),
                  within=sum(ok for _,t,ok in values if t<=target),samples=values),separators=(',',':')),flush=True)
        print('RECON '+json.dumps(dict(users=n,visits=Appointment.objects.filter(status='pending').count(),
              receipts=StockMovement.objects.filter(reason='receipt').count(),sales=Order.objects.count()-20,
              deductions=StockMovement.objects.filter(reason='sale').count(),reviews=InventoryReview.objects.count(),
              balanced=Product.objects.filter(pk__in=[p.pk for p in self.products[:20]],stock_quantity=100).count())),flush=True)

    def test_05(self): self.run_work(5)
    def test_10(self): self.run_work(10)
    def test_20(self): self.run_work(20)
