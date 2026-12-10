from datetime import datetime, time, timedelta
from unittest.mock import patch
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from .models import Appointment, AppointmentChange, User
from . import services


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AppointmentPagesTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(username='one@example.com', email='one@example.com', first_name='Alex', role='customer')
        self.other = User.objects.create_user(username='two@example.com', email='two@example.com', first_name='Taylor', role='customer')
        self.staff = User.objects.create_user(username='staff@example.com', email='staff@example.com', role='staff')
        self.owner = User.objects.create_user(username='owner@example.com', email='owner@example.com', role='owner')
        self.day = timezone.localdate() + timedelta(days=2)
        self.ten = timezone.make_aware(datetime.combine(self.day, time(10)))
        self.data = {'service':'eye_exam','date':self.day.isoformat(),'time':'10:00','note':'Please assist.'}
        self.client.force_login(self.customer)

    def booking(self, customer=None, hour=10, service='eye_exam'):
        return services.create_appointment(customer=customer or self.customer,service=service,start=self.ten.replace(hour=hour),actor=customer or self.customer)

    def test_book_history_detail_and_repeat_submission(self):
        response = self.client.post(reverse('appointment-book'), self.data)
        appointment = Appointment.objects.get()
        self.assertRedirects(response, reverse('appointment-detail',args=[appointment.pk]))
        self.assertEqual(appointment.status,'pending')
        self.assertContains(self.client.get(reverse('appointment-list')), 'Eye Examination')
        self.assertContains(self.client.get(response.url), 'Please assist.')
        self.assertEqual(self.client.post(reverse('appointment-book'),self.data).status_code,200)
        self.assertEqual(Appointment.objects.count(),1)

    def test_ownership_and_team_only_endpoints(self):
        appointment = self.booking(self.other)
        for name in ['appointment-detail','appointment-reschedule','appointment-cancel']:
            self.assertEqual(self.client.get(reverse(name,args=[appointment.pk])).status_code,404)
        self.assertNotContains(self.client.get(reverse('appointment-list')),f'View #{appointment.pk}')
        self.assertEqual(self.client.post(reverse('appointment-status',args=[appointment.pk]),{'status':'confirmed'}).status_code,403)
        self.assertEqual(self.client.get(reverse('appointment-walk-in')).status_code,403)
        response=self.client.get(reverse('appointment-availability'),{'date':self.day.isoformat(),'appointment':appointment.pk})
        self.assertEqual(response.status_code,404)

    def test_invalid_times_and_customer_overlap(self):
        for data in [dict(self.data,time='07:00'),dict(self.data,time='17:30'),dict(self.data,date=(self.day-timedelta(days=5)).isoformat()),dict(self.data,service='unknown')]:
            self.assertEqual(self.client.post(reverse('appointment-book'),data).status_code,200)
        self.assertEqual(Appointment.objects.count(),0)
        self.booking(service='frame_fitting')
        response=self.client.post(reverse('appointment-book'),self.data)
        self.assertEqual(response.status_code,200)
        self.assertEqual(Appointment.objects.count(),1)
        with self.assertRaises(ValidationError): self.booking(service='eye_exam')

    def test_availability_is_scoped_and_discloses_no_patient_data(self):
        self.booking(service='frame_fitting')
        response=self.client.get(reverse('appointment-availability'),{'date':self.day.isoformat(),'service':'eye_exam'})
        self.assertEqual(response.status_code,200)
        self.assertNotIn('10:00',[x['value'] for x in response.json()['slots']])
        self.assertNotContains(response,self.customer.email)
        self.assertNotContains(response,self.customer.first_name)
        self.assertEqual(self.client.get(reverse('appointment-availability'),{'date':'bad','service':'eye_exam'}).status_code,400)
        self.assertEqual(self.client.get(reverse('appointment-availability'),{'date':self.day.isoformat(),'service':'bad'}).status_code,400)

    def test_refresh_fallback_does_not_create_booking(self):
        response=self.client.post(reverse('appointment-book'),dict(self.data,action='load'))
        self.assertContains(response,'10:00 AM')
        self.assertEqual(Appointment.objects.count(),0)

    def test_reschedule_approval_rechecks_conflicts_and_keeps_original(self):
        appointment=self.booking()
        url=reverse('appointment-reschedule',args=[appointment.pk])
        self.assertEqual(self.client.post(url,dict(self.data,time='12:00')).status_code,302)
        change=AppointmentChange.objects.get()
        self.client.post(url,dict(self.data,time='14:00'))
        self.assertEqual(AppointmentChange.objects.count(),1)
        appointment.refresh_from_db();self.assertEqual(appointment.starts_at,self.ten)
        competing=self.booking(self.other,hour=12)
        self.client.force_login(self.staff)
        review=reverse('appointment-review',args=[change.pk])
        response=self.client.post(review,{'decision':'approve'},follow=True)
        self.assertContains(response,'already reserved')
        appointment.refresh_from_db();change.refresh_from_db()
        self.assertEqual(appointment.starts_at,self.ten);self.assertEqual(change.status,'pending')
        services.set_appointment_status(competing.pk,'cancelled',self.staff)
        self.client.post(review,{'decision':'approve'})
        appointment.refresh_from_db();change.refresh_from_db()
        self.assertEqual(appointment.starts_at,self.ten.replace(hour=12));self.assertEqual(change.status,'approved')
        self.booking(self.other)

    def test_cancel_requires_review_then_releases_slot(self):
        appointment=self.booking()
        self.client.post(reverse('appointment-cancel',args=[appointment.pk]),{'reason':'Plans changed'})
        change=AppointmentChange.objects.get()
        with self.assertRaises(ValidationError): self.booking(self.other)
        self.client.force_login(self.owner)
        self.client.post(reverse('appointment-review',args=[change.pk]),{'decision':'approve'})
        appointment.refresh_from_db();self.assertEqual(appointment.status,'cancelled')
        self.booking(self.other)

    def test_decline_and_status_transitions_close_stale_requests(self):
        appointment=self.booking()
        change=services.request_appointment_change(appointment,kind='cancel',actor=self.customer)
        self.client.force_login(self.staff)
        self.client.post(reverse('appointment-review',args=[change.pk]),{'decision':'reject'})
        appointment.refresh_from_db();self.assertEqual(appointment.status,'pending')
        change=services.request_appointment_change(appointment,kind='cancel',actor=self.customer)
        url=reverse('appointment-status',args=[appointment.pk])
        self.assertEqual(self.client.get(url).status_code,405)
        self.client.post(url,{'status':'completed'})
        appointment.refresh_from_db();self.assertEqual(appointment.status,'pending')
        for status in ['confirmed','checked_in','completed']:
            self.client.post(url,{'status':status})
        appointment.refresh_from_db();change.refresh_from_db()
        self.assertEqual(appointment.status,'completed');self.assertEqual(change.status,'rejected')
        self.assertEqual(self.client.get(reverse('appointment-detail',args=[appointment.pk])).status_code,200)

    def test_walkin_existing_new_customer_and_rollback(self):
        self.client.force_login(self.staff)
        url=reverse('appointment-walk-in')
        self.assertEqual(self.client.post(url,dict(self.data,customer=self.customer.pk)).status_code,302)
        data=dict(self.data,time='12:00',first_name='New',last_name='Patient',email='new@example.com',phone='09123456789')
        self.assertEqual(self.client.post(url,data).status_code,302)
        new=User.objects.get(email='new@example.com')
        self.assertEqual(new.role,'customer');self.assertTrue(hasattr(new,'customer_record'))
        self.assertEqual(Appointment.objects.filter(source='walk_in').count(),2)
        with patch('clinic.appointment_views.services.create_appointment',side_effect=ValidationError('Slot just taken.')):
            response=self.client.post(url,dict(data,time='14:00',email='rollback@example.com'))
        self.assertContains(response,'Slot just taken.')
        self.assertFalse(User.objects.filter(email='rollback@example.com').exists())
        self.assertEqual(self.client.post(url,dict(data,time='14:00',phone='abc')).status_code,200)
        self.assertEqual(User.objects.filter(email='new@example.com').count(),1)

    def test_filter_pagination_and_html_escaping(self):
        appointment=self.booking()
        appointment.note='<script>alert(1)</script>';appointment.save()
        self.assertContains(self.client.get(reverse('appointment-detail',args=[appointment.pk])),'&lt;script&gt;')
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse('appointment-list'),{'q':'Alex','status':'pending'}),'Alex')
        self.assertContains(self.client.get(reverse('appointment-list'),{'q':'Not found'}),'No appointments found')
        self.assertEqual(self.client.get(reverse('appointment-list'),{'page':'bad'}).status_code,200)

    def test_csrf_and_anonymous_login_routes(self):
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.customer)
        self.assertEqual(csrf.post(reverse('appointment-book'),self.data).status_code,403)
        self.client.logout()
        self.assertRedirects(self.client.get(reverse('appointment-book')),reverse('customer-login'))
        self.assertRedirects(self.client.get(reverse('appointment-walk-in')),reverse('team-login'))

    def test_reschedule_keeps_service_and_walkin_choices_respect_customer(self):
        appointment=self.booking(service='frame_fitting')
        url=reverse('appointment-reschedule',args=[appointment.pk])
        response=self.client.post(url,dict(self.data,action='load',service='eye_exam'))
        self.assertEqual(response.context['form']['service'].value(),'frame_fitting')
        self.client.force_login(self.staff)
        response=self.client.post(reverse('appointment-walk-in'),dict(self.data,action='load',customer=self.customer.pk))
        self.assertNotIn('10:00',dict(response.context['form'].fields['time'].choices))

    def test_customer_cannot_review_and_past_visit_cannot_be_changed(self):
        appointment=self.booking()
        change=services.request_appointment_change(appointment,kind='cancel',actor=self.customer)
        response=self.client.post(reverse('appointment-review',args=[change.pk]),{'decision':'approve'})
        self.assertEqual(response.status_code,403)
        change.refresh_from_db();self.assertEqual(change.status,'pending')
        Appointment.objects.filter(pk=appointment.pk).update(starts_at=timezone.now()-timedelta(hours=2))
        response=self.client.post(reverse('appointment-cancel',args=[appointment.pk]),{'reason':'Late'})
        self.assertContains(response,'already started')
