import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from django.db import DatabaseError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from .auth_limits import consume
from .models import AuthWindow, User


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SecurityTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='owner@example.com', email='owner@example.com', password='ExistingPass123!', role='owner')
        self.staff = User.objects.create_user(username='staff@example.com', email='staff@example.com', password='ExistingPass123!', role='staff')
        self.customer = User.objects.create_user(username='customer@example.com', email='customer@example.com', password='ExistingPass123!', role='customer')

    def test_owner_creates_staff_without_role_escalation(self):
        self.client.force_login(self.owner)
        data = dict(first_name='Clinic', last_name='Staff', email='new@example.com', phone='09123456789', password1='StrongDifferent123!', password2='StrongDifferent123!', role='owner', is_superuser=True)
        self.assertEqual(self.client.post(reverse('staff-accounts'), data).status_code, 302)
        user = User.objects.get(email='new@example.com')
        self.assertEqual(user.role, 'staff'); self.assertFalse(user.is_superuser)
        self.assertTrue(user.check_password(data['password1']))
        for actor in [self.staff, self.customer]:
            self.client.force_login(actor)
            self.assertEqual(self.client.get(reverse('staff-accounts')).status_code, 403)
            self.assertEqual(self.client.post(reverse('staff-accounts'), data).status_code, 403)

    def test_staff_deactivation_revokes_sessions_and_tokens_after_reactivation(self):
        session = Client(); session.force_login(self.staff)
        Token.objects.create(user=self.staff)
        self.client.force_login(self.owner)
        url = reverse('staff-state', args=[self.staff.pk])
        self.assertEqual(self.client.post(url, {'state': 'inactive'}).status_code, 302)
        self.assertFalse(Token.objects.filter(user=self.staff).exists())
        self.client.post(url, {'state': 'active'})
        self.assertEqual(session.get(reverse('clinic-dashboard')).status_code, 302)
        self.assertEqual(self.client.post(reverse('staff-state', args=[self.owner.pk]), {'state':'inactive'}).status_code, 404)
        csrf = Client(enforce_csrf_checks=True); csrf.force_login(self.owner)
        self.assertEqual(csrf.post(url, {'state':'inactive'}).status_code, 403)

    def test_password_change_retains_current_session_and_revokes_other_access(self):
        self.client.force_login(self.customer)
        other = Client(); other.force_login(self.customer)
        Token.objects.create(user=self.customer)
        url = reverse('account-password')
        response = self.client.post(url, {'old_password':'ExistingPass123!', 'new_password1':'ReplacementPass456!', 'new_password2':'ReplacementPass456!'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(reverse('customer-dashboard')).status_code, 200)
        self.assertEqual(other.get(reverse('customer-dashboard')).status_code, 302)
        self.assertFalse(Token.objects.filter(user=self.customer).exists())

    def test_rate_bucket_rollover_and_shared_persistence(self):
        with patch('clinic.auth_limits.time.time', return_value=1000):
            self.assertTrue(consume('test', 'ip', 2, 60))
            self.assertTrue(consume('test', 'ip', 2, 60))
            self.assertFalse(consume('test', 'ip', 2, 60))
            self.assertEqual(AuthWindow.objects.get().attempts, 2)
            self.assertNotIn('ip', AuthWindow.objects.get().key)
        with patch('clinic.auth_limits.time.time', return_value=1060):
            self.assertTrue(consume('test', 'ip', 2, 60))

    def test_login_limit_ignores_untrusted_forwarded_header(self):
        with patch('clinic.auth_limits.time.time', return_value=1000):
            for _ in range(50): consume('login', '127.0.0.1', 50, 900)
            response = self.client.post('/login/', {'email':'unknown@example.com', 'password':'wrong'}, HTTP_X_FORWARDED_FOR='spoofed')
            self.assertEqual(response.status_code, 429)
            self.assertIn('Retry-After', response)
            response = self.client.post('/api/auth/team/login/', {'email':'unknown@example.com', 'password':'wrong'})
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.json()['detail'], 'Too many attempts. Please try again later.')

    def test_health_checks_database_and_hides_errors(self):
        self.assertEqual(self.client.get('/api/health/').json(), {'status':'ok'})
        with patch('clinic.views.connection.cursor', side_effect=DatabaseError('private database address')):
            response = self.client.get('/api/health/')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b'private', response.content)

    def test_media_rejects_documents_traversal_and_unsafe_methods(self):
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            Path(folder, 'test.png').write_bytes(b'test-image')
            Path(folder, 'private.txt').write_text('secret')
            self.assertEqual(self.client.get('/media/test.png').status_code, 200)
            self.assertEqual(self.client.get('/media/private.txt').status_code, 404)
            self.assertEqual(self.client.get('/media/../test.png').status_code, 404)
            self.assertEqual(self.client.post('/media/test.png').status_code, 405)

    def test_old_auth_windows_can_be_cleaned(self):
        from django.core.management import call_command
        old = AuthWindow.objects.create(key='old')
        AuthWindow.objects.filter(pk=old.pk).update(created_at=timezone.now()-timedelta(days=3))
        AuthWindow.objects.create(key='current')
        call_command('cleanup_auth_windows')
        self.assertEqual(list(AuthWindow.objects.values_list('key', flat=True)), ['current'])
