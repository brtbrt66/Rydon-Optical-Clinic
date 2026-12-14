from datetime import datetime,time,timedelta
from django.test import TestCase,Client,override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from .models import User,Appointment,Prescription,PrescriptionTemplate,AuditEvent,Product
from . import prescription_services,services
from .prescription_preset import initial_fields

@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PrescriptionWorkflowTests(TestCase):
    def setUp(self):
        self.owner=User.objects.create_user(username='owner@example.com',email='owner@example.com',role='owner',first_name='Clinic',last_name='Optometrist')
        self.staff=User.objects.create_user(username='staff@example.com',email='staff@example.com',role='staff')
        self.customer=User.objects.create_user(username='customer@example.com',email='customer@example.com',role='customer',first_name='Alex',last_name='Test',phone='09123456789')
        self.other=User.objects.create_user(username='other@example.com',email='other@example.com',role='customer')
        start=timezone.make_aware(datetime.combine(timezone.localdate()-timedelta(days=1),time(10)))
        self.exam=Appointment.objects.create(customer=self.customer,service='eye_exam',resource='optometrist',starts_at=start,ends_at=start+timedelta(hours=1),status='completed',created_by=self.staff)
        self.fields=[{'key':'od_sph','label':'OD Sph','kind':'decimal','required':True,'precision':2,'minimum':'-30','maximum':'30'},{'key':'os_sph','label':'OS Sph','kind':'decimal','required':True,'precision':2,'minimum':'-30','maximum':'30'},{'key':'note','label':'Note','kind':'text','required':False}]
        self.client.force_login(self.owner)
    def template(self,fields=None):
        return prescription_services.approve_template(actor=self.owner,name='Synthetic test form',fields=fields or self.fields)
    def save(self,**kwargs):
        return prescription_services.save(appointment=self.exam,actor=self.owner,details={'od_sph':'-1.25','os_sph':'0.00'},**kwargs)
    def setup_data(self,fields=None):
        fields=fields or initial_fields()
        data={'name':'Rydon Eyeglass Prescription','confirmed':'on','fields-TOTAL_FORMS':len(fields),'fields-INITIAL_FORMS':str(len(fields)),'fields-MIN_NUM_FORMS':'1','fields-MAX_NUM_FORMS':'50'}
        for i,rule in enumerate(fields):
            for name,value in rule.items(): data[f'fields-{i}-{name}']='on' if value is True else value
        return data
    def test_setup_has_clinic_preset_and_requires_owner_approval(self):
        response=self.client.get(reverse('prescription-setup'))
        self.assertContains(response,'Company name');self.assertContains(response,'OD (Right)');self.assertContains(response,'PD (mm)')
        data=self.setup_data();data.pop('confirmed')
        self.assertEqual(self.client.post(reverse('prescription-setup'),data).status_code,200)
        self.assertEqual(PrescriptionTemplate.objects.count(),0)
        response=self.client.post(reverse('prescription-setup'),self.setup_data())
        self.assertEqual(response.status_code,302,(response.context['form'].errors,response.context['rules'].errors,response.context['rules'].non_form_errors()) if response.context else '')
        template=PrescriptionTemplate.objects.get();self.assertEqual(len(template.fields),17);self.assertEqual(template.approved_by,self.owner)
    def test_setup_duplicate_fields_and_invalid_limits_rejected(self):
        fields=[dict(self.fields[0],minimum='5',maximum='1'),self.fields[0]]
        self.assertEqual(self.client.post(reverse('prescription-setup'),self.setup_data(fields)).status_code,200)
        self.assertEqual(PrescriptionTemplate.objects.count(),0)
        duplicate=[dict(self.fields[0]),dict(self.fields[0])]
        self.assertEqual(self.client.post(reverse('prescription-setup'),self.setup_data(duplicate)).status_code,200)
        self.assertEqual(PrescriptionTemplate.objects.count(),0)
    def test_no_form_blocks_entry_and_api_save(self):
        self.assertRedirects(self.client.get(reverse('prescription-edit',args=[self.exam.pk])),reverse('prescription-setup'))
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError): self.save()
        self.assertEqual(Prescription.objects.count(),0)
    def test_web_draft_review_finalize_and_customer_read(self):
        template=self.template()
        url=reverse('prescription-edit',args=[self.exam.pk])
        response=self.client.post(url,{'template_id':template.pk,'revision':0,'od_sph':'-1.25','os_sph':'0.00','note':'Exam complete'})
        rx=Prescription.objects.get();self.assertRedirects(response,reverse('prescription-review',args=[rx.pk]))
        self.assertIsNone(rx.finalized_at);self.assertEqual(rx.details['os_sph'],'0.00')
        self.assertContains(self.client.get(response.url),'OD Sph')
        result=self.client.post(reverse('prescription-finalize',args=[rx.pk]),{'revision':rx.revision,'confirm':'on'})
        self.assertEqual(result.status_code,302);rx.refresh_from_db();self.assertIsNotNone(rx.finalized_at)
        self.client.force_login(self.customer)
        self.assertContains(self.client.get(reverse('account-prescription-detail',args=[rx.pk])),'OD Sph')
        self.assertContains(self.client.get(reverse('account-prescription-detail',args=[rx.pk])),'Print prescription')
    def test_draft_allows_missing_required_finalize_rejects(self):
        template=self.template()
        rx=prescription_services.save(appointment=self.exam,actor=self.owner,details={},template_id=template.pk,revision=0)
        response=self.client.post(reverse('prescription-finalize',args=[rx.pk]),{'revision':rx.revision,'confirm':'on'},follow=True)
        self.assertContains(response,'required');rx.refresh_from_db();self.assertIsNone(rx.finalized_at)
    def test_validated_numbers_and_unknown_fields_atomic(self):
        self.template()
        api=APIClient();api.force_authenticate(user=self.owner)
        for details in [{'od_sph':'NaN'},{'od_sph':'31'},{'od_sph':'-1.255'},{'od_sph':True},{'unknown':'abc'}]:
            response=api.post('/api/prescriptions/',{'appointment':self.exam.pk,'details':details},format='json')
            self.assertEqual(response.status_code,400,response.data)
        self.assertEqual(Prescription.objects.count(),0)
    def test_form_types_and_phone_validation(self):
        fields=[{'key':'phone','label':'Phone','kind':'phone','required':True},{'key':'axis','label':'Axis','kind':'integer','required':True,'minimum':'0','maximum':'180'},{'key':'date','label':'Date','kind':'date','required':True},{'key':'lens','label':'Lens','kind':'choice','required':True,'choices':['A','B']}]
        template=self.template(fields)
        from rest_framework.exceptions import ValidationError
        data={'phone':'09123456789','axis':'90','date':'2026-12-10','lens':'A'}
        for key,value in [('phone','123'),('axis','1.0'),('axis','181'),('date','bad'),('lens','C')]:
            with self.assertRaises(ValidationError): prescription_services.save(appointment=self.exam,actor=self.owner,details={**data,key:value},template_id=template.pk,finalize=True)
        rx=prescription_services.save(appointment=self.exam,actor=self.owner,details=data,template_id=template.pk,finalize=True)
        self.assertEqual(rx.details['axis'],90)
    def test_stale_and_duplicate_submissions_are_rejected(self):
        self.template();rx=self.save(revision=0)
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError): self.save(revision=0)
        updated=self.save(revision=rx.revision)
        self.assertEqual(updated.revision,2);self.assertEqual(Prescription.objects.count(),1)
    def test_finalized_record_immutable_and_audited(self):
        self.template();rx=self.save(finalize=True)
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError): self.save(revision=rx.revision)
        self.assertEqual(AuditEvent.objects.filter(action='prescription_finalized',object_id=rx.pk).count(),1)
        self.assertNotIn('-1.25',str(AuditEvent.objects.get(action='prescription_finalized').changed_fields))
    def test_form_versions_are_preserved(self):
        old=self.template();rx=self.save()
        new=self.template([dict(self.fields[0],label='New field label')])
        self.assertNotEqual(old.pk,new.pk)
        rx.refresh_from_db();self.assertEqual(rx.form_template_id,old.pk)
        response=self.client.get(reverse('prescription-review',args=[rx.pk]));self.assertContains(response,'OD Sph');self.assertNotContains(response,'New field label')
    def test_roles_own_records_and_draft_privacy(self):
        self.template();rx=self.save()
        for user in [self.staff,self.customer,self.other]:
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('prescription-setup')).status_code,403)
            self.assertEqual(self.client.get(reverse('prescription-edit',args=[self.exam.pk])).status_code,403)
            self.assertEqual(self.client.post(reverse('prescription-finalize',args=[rx.pk]),{'confirm':'on','revision':rx.revision}).status_code,403)
            self.assertEqual(self.client.get(reverse('account-prescription-detail',args=[rx.pk])).status_code,404)
            api=APIClient();api.force_authenticate(user=user);self.assertEqual(api.get(f'/api/prescriptions/{rx.pk}/').status_code,404)
        self.client.force_login(self.staff);self.assertNotContains(self.client.get(reverse('prescription-list')),f'View #{rx.pk}')
        rx=self.save(finalize=True,revision=rx.revision)
        self.client.force_login(self.staff);self.assertEqual(self.client.get(reverse('prescription-review',args=[rx.pk])).status_code,200)
        self.client.force_login(self.other);self.assertEqual(self.client.get(reverse('account-prescription-detail',args=[rx.pk])).status_code,404)
    def test_completed_eye_exam_only(self):
        self.template()
        for field,value in [('status','confirmed'),('service','frame_fitting')]:
            original=getattr(self.exam,field);setattr(self.exam,field,value);self.exam.save()
            from rest_framework.exceptions import ValidationError
            with self.assertRaises(ValidationError): self.save()
            self.assertEqual(self.client.get(reverse('prescription-edit',args=[self.exam.pk])).status_code,404)
            setattr(self.exam,field,original);self.exam.save()
    def test_finalization_post_csrf_confirmation_and_output_escaping(self):
        self.template();rx=prescription_services.save(appointment=self.exam,actor=self.owner,details={'note':'<script>test</script>'})
        url=reverse('prescription-finalize',args=[rx.pk])
        self.assertContains(self.client.get(reverse('prescription-review',args=[rx.pk])),'&lt;script&gt;test&lt;/script&gt;')
        self.assertEqual(self.client.get(url).status_code,405)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post(url,{'revision':rx.revision,'confirm':'on'}).status_code,403)
        self.client.post(url,{'revision':rx.revision});rx.refresh_from_db();self.assertIsNone(rx.finalized_at)
    def test_finalized_prescription_unlocks_lens_order_only(self):
        self.template();rx=self.save()
        product=Product.objects.create(sku='RX-TEST',name='Prescription lens',category='prescription_lens',price=1000)
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError): services.create_order(customer=self.customer,item_data=[{'product_id':product.pk,'quantity':1}],actor=self.staff)
        self.save(finalize=True,revision=rx.revision)
        order=services.create_order(customer=self.customer,item_data=[{'product_id':product.pk,'quantity':1}],actor=self.staff)
        self.assertEqual(order.customer_id,self.customer.pk)

    def test_unused_extra_field_does_not_block_setup(self):
        data=self.setup_data();index=int(data['fields-TOTAL_FORMS'])
        data['fields-TOTAL_FORMS']=index+1
        data[f'fields-{index}-kind']='';data[f'fields-{index}-precision']='2'
        response=self.client.post(reverse('prescription-setup'),data)
        self.assertEqual(response.status_code,302)
        self.assertEqual(len(PrescriptionTemplate.objects.get().fields),17)
