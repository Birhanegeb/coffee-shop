from django.contrib.auth import get_user_model
from django.test import TestCase


class AdminLogoutTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser('owner', 'owner@example.com', 'a-long-test-pass-1')
        self.client.login(username='owner', password='a-long-test-pass-1')

    def test_logout_redirects_to_login_and_ends_session(self):
        self.assertEqual(self.client.get('/django-admin/').status_code, 200)
        r = self.client.post('/django-admin/logout/')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers['Location'], '/accounts/login/')
        after = self.client.get('/django-admin/')
        self.assertEqual(after.status_code, 302)
        self.assertIn('/django-admin/login/', after.headers['Location'])

    def test_logout_requires_post(self):
        self.assertEqual(self.client.get('/django-admin/logout/').status_code, 405)
