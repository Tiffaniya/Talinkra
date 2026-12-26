from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from companies.models import Company
from .models import UserProfile

User = get_user_model()


class AuthenticationFlowTests(TestCase):
    """Verify Talinkra authentication, role registration, session management, and access control."""

    def setUp(self):
        self.login_url = reverse('accounts:login')
        self.register_url = reverse('accounts:register')
        self.logout_url = reverse('accounts:logout')
        self.dashboard_url = reverse('accounts:dashboard')
        self.candidate_dashboard_url = reverse('candidate:dashboard')
        self.candidate_legacy_dashboard_url = reverse('accounts:candidate_dashboard')
        self.employer_dashboard_url = reverse('employer:dashboard')
        self.employer_legacy_dashboard_url = reverse('accounts:employer_dashboard')

    def test_login_page_loads_with_real_form_and_no_placeholder(self):
        response = self.client.get(self.login_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sign In to Talinkra')
        self.assertContains(response, 'name="identifier"')
        self.assertContains(response, 'name="password"')
        self.assertContains(response, 'name="remember_me"')
        self.assertContains(response, reverse('accounts:password_reset'))
        self.assertContains(response, reverse('accounts:register'))
        self.assertNotContains(response, 'Authentication UI will be built in Step 7.')

    def test_register_page_loads_with_both_role_options_and_no_placeholder(self):
        response = self.client.get(self.register_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Register as Candidate')
        self.assertContains(response, 'Register as Employer')
        self.assertNotContains(response, 'Registration UI will be built in Step 7.')

    def test_candidate_registration_works_and_assigns_candidate_role(self):
        response = self.client.post(
            f'{self.register_url}?role=candidate',
            {
                'account_type': 'candidate',
                'full_name': 'Alex Morgan',
                'email': 'Alex.Morgan@Example.com',
                'phone_number': '+1 555 010 9999',
                'password1': 'TalinkraPass2026!',
                'password2': 'TalinkraPass2026!',
                'accept_terms': 'on',
            },
        )
        self.assertRedirects(response, self.candidate_dashboard_url)

        user = User.objects.get(email='alex.morgan@example.com')
        self.assertEqual(user.first_name, 'Alex')
        self.assertEqual(user.last_name, 'Morgan')
        self.assertTrue(user.check_password('TalinkraPass2026!'))
        self.assertNotEqual(user.password, 'TalinkraPass2026!')
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

        self.assertEqual(user.profile.role, UserProfile.Role.CANDIDATE)
        self.assertEqual(user.profile.phone_number, '+1 555 010 9999')
        self.assertTrue(user.profile.accepted_terms)

    def test_employer_registration_works_and_assigns_employer_role(self):
        response = self.client.post(
            f'{self.register_url}?role=employer',
            {
                'account_type': 'employer',
                'contact_name': 'Jordan Lee',
                'email': 'jordan@northstarlabs.io',
                'company_name': 'Northstar Labs',
                'password1': 'EmployerSecure2026!',
                'password2': 'EmployerSecure2026!',
                'accept_terms': 'on',
            },
        )
        self.assertRedirects(response, self.employer_dashboard_url)

        user = User.objects.get(email='jordan@northstarlabs.io')
        self.assertEqual(user.first_name, 'Jordan')
        self.assertEqual(user.last_name, 'Lee')
        self.assertTrue(user.check_password('EmployerSecure2026!'))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

        self.assertEqual(user.profile.role, UserProfile.Role.EMPLOYER)
        self.assertEqual(user.profile.company_name, 'Northstar Labs')
        self.assertIsNotNone(user.profile.company)
        self.assertTrue(Company.objects.filter(name='Northstar Labs').exists())

    def test_public_admin_registration_is_rejected(self):
        response = self.client.post(
            self.register_url,
            {
                'account_type': 'admin',
                'full_name': 'Sneaky Admin',
                'email': 'admin-attempt@example.com',
                'password1': 'TalinkraPass2026!',
                'password2': 'TalinkraPass2026!',
                'accept_terms': 'on',
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(User.objects.filter(email='admin-attempt@example.com').exists())

    def test_duplicate_email_validation(self):
        User.objects.create_user(
            username='existinguser',
            email='taken@example.com',
            password='ExistingPassword123!',
        )

        response = self.client.post(
            self.register_url,
            {
                'account_type': 'candidate',
                'full_name': 'Another User',
                'email': 'TAKEN@EXAMPLE.COM',
                'password1': 'TalinkraPass2026!',
                'password2': 'TalinkraPass2026!',
                'accept_terms': 'on',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'An account with this email address already exists.')
        self.assertEqual(User.objects.filter(email__iexact='taken@example.com').count(), 1)

    def test_password_mismatch_validation(self):
        response = self.client.post(
            self.register_url,
            {
                'account_type': 'candidate',
                'full_name': 'Mismatch Tester',
                'email': 'mismatch@example.com',
                'password1': 'TalinkraPass2026!',
                'password2': 'DifferentPass2026!',
                'accept_terms': 'on',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Passwords do not match.')
        self.assertFalse(User.objects.filter(email='mismatch@example.com').exists())

    def test_login_with_valid_email_and_username_redirects_by_role(self):
        candidate = User.objects.create_user(
            username='cand_user',
            email='cand@example.com',
            password='CandidatePass2026!',
            first_name='Sam',
        )
        UserProfile.objects.create(user=candidate, role=UserProfile.Role.CANDIDATE)

        employer = User.objects.create_user(
            username='emp_user',
            email='emp@example.com',
            password='EmployerPass2026!',
            first_name='Pat',
        )
        UserProfile.objects.create(
            user=employer,
            role=UserProfile.Role.EMPLOYER,
            company_name='Acme Hiring',
        )

        # Login with email (case-insensitive) for candidate
        resp_cand = self.client.post(
            self.login_url,
            {
                'identifier': 'CAND@EXAMPLE.COM',
                'password': 'CandidatePass2026!',
                'remember_me': 'on',
            },
        )
        self.assertRedirects(resp_cand, self.candidate_dashboard_url)
        self.assertEqual(self.client.session.get_expiry_age(), 1209600)

        # Logout then login with username for employer (without remember_me)
        self.client.post(self.logout_url)
        resp_emp = self.client.post(
            self.login_url,
            {
                'identifier': 'emp_user',
                'password': 'EmployerPass2026!',
            },
        )
        self.assertRedirects(resp_emp, self.employer_dashboard_url)
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_login_with_invalid_credentials_shows_error_and_stays_logged_out(self):
        User.objects.create_user(
            username='validuser',
            email='valid@example.com',
            password='CorrectPassword2026!',
        )

        response = self.client.post(
            self.login_url,
            {
                'identifier': 'valid@example.com',
                'password': 'WrongPassword999!',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Invalid email/username or password.')
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_logout_ends_session_and_redirects_home(self):
        user = User.objects.create_user(
            username='logoutuser',
            email='logout@example.com',
            password='LogoutPass2026!',
        )
        UserProfile.objects.create(user=user, role=UserProfile.Role.CANDIDATE)
        self.client.force_login(user)

        response = self.client.post(self.logout_url, follow=True)
        self.assertRedirects(response, reverse('core:home'))
        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertContains(response, 'Sign In')

    def test_unauthorized_users_cannot_access_protected_pages(self):
        # Anonymous users are redirected to login
        for protected_url in (
            self.dashboard_url,
            self.candidate_dashboard_url,
            self.candidate_legacy_dashboard_url,
            self.employer_dashboard_url,
            self.employer_legacy_dashboard_url,
        ):
            with self.subTest(url=protected_url):
                resp = self.client.get(protected_url)
                self.assertEqual(resp.status_code, 302)
                self.assertIn(self.login_url, resp['Location'])

        # Role isolation: candidate cannot open employer dashboard, and vice versa
        candidate = User.objects.create_user(username='c1', email='c1@example.com', password='PassWord123!')
        UserProfile.objects.create(user=candidate, role=UserProfile.Role.CANDIDATE)
        self.client.force_login(candidate)
        self.assertEqual(self.client.get(self.employer_dashboard_url).status_code, 403)
        self.assertEqual(self.client.get(self.candidate_dashboard_url).status_code, 200)

        employer = User.objects.create_user(username='e1', email='e1@example.com', password='PassWord123!')
        UserProfile.objects.create(user=employer, role=UserProfile.Role.EMPLOYER, company_name='Beta Corp')
        self.client.force_login(employer)
        self.assertEqual(self.client.get(self.candidate_dashboard_url).status_code, 403)
        self.assertEqual(self.client.get(self.employer_dashboard_url).status_code, 200)
        self.assertEqual(self.client.get(self.employer_legacy_dashboard_url).status_code, 200)

    def test_password_reset_flow_end_to_end(self):
        user = User.objects.create_user(
            username='resetuser',
            email='reset@example.com',
            password='OldPassword2026!',
        )
        UserProfile.objects.create(user=user, role=UserProfile.Role.CANDIDATE)

        reset_resp = self.client.post(
            reverse('accounts:password_reset'),
            {'email': 'reset@example.com'},
        )
        self.assertRedirects(reset_resp, reverse('accounts:password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)

        # Extract reset path from email body
        body = mail.outbox[0].body
        reset_path = next(
            line.strip().split('://', 1)[1].split('/', 1)[1]
            for line in body.splitlines()
            if '/accounts/reset/' in line
        )
        confirm_url = f'/{reset_path}'

        confirm_get = self.client.get(confirm_url, follow=True)
        self.assertEqual(confirm_get.status_code, 200)

        confirm_post = self.client.post(
            confirm_get.redirect_chain[-1][0],
            {
                'new_password1': 'NewSecurePass2026!',
                'new_password2': 'NewSecurePass2026!',
            },
        )
        self.assertRedirects(confirm_post, reverse('accounts:password_reset_complete'))

        user.refresh_from_db()
        self.assertTrue(user.check_password('NewSecurePass2026!'))

    def test_employer_registration_saves_and_validates_phone_number(self):
        # Invalid phone number is rejected
        bad_resp = self.client.post(
            f'{self.register_url}?role=employer',
            {
                'account_type': 'employer',
                'contact_name': 'Jordan Lee',
                'email': 'badphone@northstarlabs.io',
                'company_name': 'Bad Phone Corp',
                'phone_number': 'invalid-phone-@@@',
                'password1': 'EmployerSecure2026!',
                'password2': 'EmployerSecure2026!',
                'accept_terms': 'on',
            },
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertContains(bad_resp, 'Please enter a valid phone number.')
        self.assertFalse(User.objects.filter(email='badphone@northstarlabs.io').exists())

        # Valid phone number is persisted on existing UserProfile
        good_resp = self.client.post(
            f'{self.register_url}?role=employer',
            {
                'account_type': 'employer',
                'contact_name': 'Maya Chen',
                'email': 'maya@horizon.io',
                'company_name': 'Horizon Tech',
                'phone_number': '+1 (555) 890-1234',
                'password1': 'EmployerSecure2026!',
                'password2': 'EmployerSecure2026!',
                'accept_terms': 'on',
            },
        )
        self.assertRedirects(good_resp, self.employer_dashboard_url)
        user = User.objects.get(email='maya@horizon.io')
        self.assertEqual(user.profile.role, UserProfile.Role.EMPLOYER)
        self.assertEqual(user.profile.phone_number, '+1 (555) 890-1234')

    def test_inactive_user_login_is_rejected(self):
        inactive_user = User.objects.create_user(
            username='inactive_cand',
            email='inactive@example.com',
            password='InactivePass2026!',
            is_active=False,
        )
        UserProfile.objects.create(user=inactive_user, role=UserProfile.Role.CANDIDATE)

        for identifier in ('inactive@example.com', 'inactive_cand'):
            with self.subTest(identifier=identifier):
                resp = self.client.post(
                    self.login_url,
                    {
                        'identifier': identifier,
                        'password': 'InactivePass2026!',
                    },
                )
                self.assertEqual(resp.status_code, 200)
                self.assertFalse(resp.wsgi_request.user.is_authenticated)
                self.assertContains(resp, 'Invalid email/username or password.')

    def test_open_redirect_protection_for_invalid_next_urls(self):
        candidate = User.objects.create_user(
            username='safe_cand',
            email='safe_cand@example.com',
            password='CandidatePass2026!',
        )
        UserProfile.objects.create(user=candidate, role=UserProfile.Role.CANDIDATE)

        for malicious_next in ('https://evil.example.com/steal', '//evil.example.com/phish'):
            with self.subTest(next_url=malicious_next):
                resp = self.client.post(
                    self.login_url,
                    {
                        'identifier': 'safe_cand@example.com',
                        'password': 'CandidatePass2026!',
                        'next': malicious_next,
                    },
                )
                self.assertRedirects(resp, self.candidate_dashboard_url)
                self.client.post(self.logout_url)

        # Valid same-origin next URL is honored
        jobs_url = reverse('jobs:list')
        valid_resp = self.client.post(
            self.login_url,
            {
                'identifier': 'safe_cand@example.com',
                'password': 'CandidatePass2026!',
                'next': jobs_url,
            },
        )
        self.assertRedirects(valid_resp, jobs_url)

    def test_missing_profile_and_staff_without_employer_role_are_denied(self):
        no_profile_user = User.objects.create_user(
            username='noprofile',
            email='noprofile@example.com',
            password='NoProfilePass2026!',
        )
        self.client.force_login(no_profile_user)
        for url in (
            self.dashboard_url,
            self.candidate_dashboard_url,
            self.candidate_legacy_dashboard_url,
            self.employer_dashboard_url,
        ):
            with self.subTest(user='no_profile', url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

        # Staff user without employer profile must NOT gain employer dashboard access
        staff_user = User.objects.create_user(
            username='staff_only',
            email='staff@example.com',
            password='StaffPass2026!',
            is_staff=True,
        )
        self.client.force_login(staff_user)
        self.assertEqual(self.client.get(self.employer_dashboard_url).status_code, 403)
        self.assertEqual(self.client.get(self.candidate_dashboard_url).status_code, 403)

        # Staff user with candidate profile still cannot access employer dashboard
        UserProfile.objects.create(user=staff_user, role=UserProfile.Role.CANDIDATE)
        self.assertEqual(self.client.get(self.employer_dashboard_url).status_code, 403)
        self.assertEqual(self.client.get(self.candidate_dashboard_url).status_code, 200)
