from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CandidateNotification, UserProfile
from companies.models import Company
from core.models import ContactMessage
from jobs.models import Job, JobApplication, JobCategory

User = get_user_model()


class HomepageAndRoutesTest(TestCase):
    """Verify homepage sections, live DB queries, public inner pages, and error handling."""

    def test_public_routes_return_200(self):
        route_names = [
            'core:home',
            'core:about',
            'core:contact',
            'core:privacy',
            'core:terms',
            'core:faq',
            'jobs:list',
            'companies:list',
            'accounts:login',
            'accounts:register',
        ]
        for name in route_names:
            with self.subTest(route=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'Talinkra')
                self.assertNotContains(response, 'inner-pages milestone')

    def test_homepage_empty_database_shows_honest_zero_stats_and_empty_states(self):
        response = self.client.get(reverse('core:home'))
        self.assertEqual(response.status_code, 200)

        # Hero, How It Works, Why Choose Talinkra, CTA, Navbar, Footer
        self.assertContains(response, 'Your Next Opportunity Starts With the Right Connection.')
        self.assertContains(response, 'Find Jobs')
        self.assertContains(response, 'Sign In')
        self.assertContains(response, 'Your Talent Deserves the Right Opportunity.')

        # All 8 seeded categories appear
        for cat_name in [
            'Software &amp; IT',
            'Design &amp; Creative',
            'Marketing',
            'Finance',
            'Sales',
            'Human Resources',
            'Customer Support',
            'Engineering',
        ]:
            self.assertContains(response, cat_name)

        # Honest empty states when no jobs or companies exist
        self.assertContains(response, 'No active jobs published yet')
        self.assertContains(response, 'No featured companies yet')

        # Stats match real DB counts (all 0)
        stats = {s['label']: s['value'] for s in response.context['platform_stats']}
        self.assertEqual(stats['Active Jobs'], 0)
        self.assertEqual(stats['Registered Companies'], 0)
        self.assertEqual(stats['Job Seekers'], 0)
        self.assertEqual(stats['Successful Connections'], 0)

    def test_homepage_and_search_reflect_real_database_records(self):
        company = Company.objects.create(
            name='Northstar Labs',
            industry='Software Engineering',
            location='Austin, TX',
            is_featured=True,
            is_verified=True,
        )
        software_cat = JobCategory.objects.get(slug='software-it')
        job_with_salary = Job.objects.create(
            title='Backend Python Django Developer',
            company=company,
            category=software_cat,
            location='Austin, TX',
            is_remote=True,
            employment_type=Job.EmploymentType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID,
            salary_min=95000,
            salary_max=120000,
            description='Build scalable recruitment APIs and templates.',
            required_skills='Python, Django, PostgreSQL',
        )
        candidate = User.objects.create_user(username='seeker1', password='safe-test-password-123')
        UserProfile.objects.create(user=candidate, role=UserProfile.Role.CANDIDATE)
        JobApplication.objects.create(
            job=job_with_salary,
            applicant=candidate,
            status=JobApplication.Status.HIRED,
        )

        # Homepage reflects real counts & records
        home_response = self.client.get(reverse('core:home'))
        self.assertEqual(home_response.status_code, 200)
        stats = {s['label']: s['value'] for s in home_response.context['platform_stats']}
        self.assertEqual(stats['Active Jobs'], 1)
        self.assertEqual(stats['Registered Companies'], 1)
        self.assertEqual(stats['Job Seekers'], 1)
        self.assertEqual(stats['Successful Connections'], 1)
        self.assertContains(home_response, 'Backend Python Django Developer')
        self.assertContains(home_response, 'Northstar Labs')
        self.assertContains(home_response, 'USD 95,000 - 120,000')

        # Hero search query filters real jobs
        search_response = self.client.get(reverse('jobs:list'), {'q': 'Django', 'location': 'Remote'})
        self.assertEqual(search_response.status_code, 200)
        self.assertContains(search_response, 'Backend Python Django Developer')

        # Category filter query works
        cat_response = self.client.get(reverse('jobs:list'), {'category': 'software-it'})
        self.assertEqual(cat_response.status_code, 200)
        self.assertContains(cat_response, 'Backend Python Django Developer')

        # Non-matching search shows empty state
        miss_response = self.client.get(reverse('jobs:list'), {'q': 'NonExistentRoleXYZ'})
        self.assertEqual(miss_response.status_code, 200)
        self.assertContains(miss_response, 'No matching jobs found')

        # Job & company detail pages work
        self.assertEqual(self.client.get(job_with_salary.get_absolute_url()).status_code, 200)
        self.assertEqual(self.client.get(company.get_absolute_url()).status_code, 200)

    def test_about_and_faq_pages_render_real_content(self):
        about_resp = self.client.get(reverse('core:about'))
        self.assertEqual(about_resp.status_code, 200)
        self.assertContains(about_resp, 'Live Platform Activity')
        self.assertContains(about_resp, 'Privacy-First Documents')

        faq_resp = self.client.get(reverse('core:faq'))
        self.assertEqual(faq_resp.status_code, 200)
        self.assertContains(faq_resp, 'Frequently Asked Questions')
        self.assertContains(faq_resp, '5 MB')

    def test_contact_form_validation_and_persistence(self):
        invalid_resp = self.client.post(
            reverse('core:contact'),
            {
                'full_name': 'A',
                'email': 'not-an-email',
                'subject': 'Hi',
                'message': 'Short',
            },
        )
        self.assertEqual(invalid_resp.status_code, 400)
        self.assertEqual(ContactMessage.objects.count(), 0)

        valid_resp = self.client.post(
            reverse('core:contact'),
            {
                'full_name': 'Jordan Taylor',
                'email': 'jordan@example.com',
                'subject': 'Employer onboarding question',
                'message': 'Could you explain how company logos are validated before publishing?',
            },
        )
        self.assertRedirects(valid_resp, reverse('core:contact'))
        self.assertEqual(ContactMessage.objects.count(), 1)
        saved_msg = ContactMessage.objects.first()
        self.assertEqual(saved_msg.email, 'jordan@example.com')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver'])
    def test_custom_404_page_renders(self):
        resp = self.client.get('/this-route-does-not-exist-talinkra/')
        self.assertEqual(resp.status_code, 404)
        self.assertContains(resp, 'Page Not Found', status_code=404)


class NotificationSystemTests(TestCase):
    """Verify Milestone 11 candidate & employer notification filtering, pagination, links, and permissions."""

    def setUp(self):
        self.candidate_a = User.objects.create_user(
            username='notif_cand_a',
            email='notif_cand_a@example.com',
            password='safe-password-123',
        )
        UserProfile.objects.create(user=self.candidate_a, role=UserProfile.Role.CANDIDATE)

        self.candidate_b = User.objects.create_user(
            username='notif_cand_b',
            email='notif_cand_b@example.com',
            password='safe-password-123',
        )
        UserProfile.objects.create(user=self.candidate_b, role=UserProfile.Role.CANDIDATE)

        self.employer_a = User.objects.create_user(
            username='notif_emp_a',
            email='notif_emp_a@example.com',
            password='safe-password-123',
        )
        UserProfile.objects.create(user=self.employer_a, role=UserProfile.Role.EMPLOYER)

        self.employer_b = User.objects.create_user(
            username='notif_emp_b',
            email='notif_emp_b@example.com',
            password='safe-password-123',
        )
        UserProfile.objects.create(user=self.employer_b, role=UserProfile.Role.EMPLOYER)

        self.company = Company.objects.create(
            owner=self.employer_a,
            name='Vanguard Systems',
            industry='Software',
            location='Remote',
        )
        self.job = Job.objects.create(
            title='Platform Engineer',
            company=self.company,
            description='Manage infrastructure and deployment pipelines.',
        )

    def test_notification_role_and_ownership_isolation(self):
        cand_notif = CandidateNotification.objects.create(
            user=self.candidate_a,
            title='Candidate Notice',
            message='Status moved to Under Review.',
            notification_type=CandidateNotification.NotificationType.STATUS_UPDATED,
            related_job=self.job,
        )
        emp_notif = CandidateNotification.objects.create(
            user=self.employer_a,
            title='Employer Notice',
            message='A new applicant applied.',
            notification_type=CandidateNotification.NotificationType.APPLICATION_RECEIVED,
            related_job=self.job,
        )

        # Anonymous redirects
        self.assertEqual(self.client.get(reverse('candidate:notifications')).status_code, 302)
        self.assertEqual(self.client.get(reverse('employer:notifications')).status_code, 302)

        # Candidate B cannot view or mark Candidate A's notification; cannot access employer inbox
        self.client.force_login(self.candidate_b)
        self.assertNotContains(self.client.get(reverse('candidate:notifications')), 'Candidate Notice')
        self.assertEqual(
            self.client.post(reverse('candidate:notification_read', args=[cand_notif.pk])).status_code,
            404,
        )
        self.assertEqual(self.client.get(reverse('employer:notifications')).status_code, 403)

        # Employer B cannot mark Employer A's notification; cannot access candidate inbox
        self.client.force_login(self.employer_b)
        self.assertNotContains(self.client.get(reverse('employer:notifications')), 'Employer Notice')
        self.assertEqual(
            self.client.post(reverse('employer:notification_read', args=[emp_notif.pk])).status_code,
            404,
        )
        self.assertEqual(self.client.get(reverse('candidate:notifications')).status_code, 403)

    def test_candidate_and_employer_notification_pagination_filter_and_mark_all(self):
        for i in range(14):
            CandidateNotification.objects.create(
                user=self.candidate_a,
                title=f'Candidate Alert {i + 1}',
                message='Alert body',
                notification_type=CandidateNotification.NotificationType.SYSTEM,
                is_read=(i % 2 == 0),
            )
            CandidateNotification.objects.create(
                user=self.employer_a,
                title=f'Employer Alert {i + 1}',
                message='Employer alert body',
                notification_type=CandidateNotification.NotificationType.APPLICATION_RECEIVED,
                related_job=self.job,
                is_read=(i % 2 == 0),
            )

        self.client.force_login(self.candidate_a)
        resp_p1 = self.client.get(reverse('candidate:notifications'))
        self.assertEqual(resp_p1.status_code, 200)
        self.assertTrue(resp_p1.context['page_obj'].has_next())
        self.assertEqual(resp_p1.context['unread_notifications_count'], 7)

        resp_unread = self.client.get(reverse('candidate:notifications'), {'filter': 'unread'})
        self.assertEqual(resp_unread.status_code, 200)
        self.assertEqual(len(resp_unread.context['notifications']), 7)

        self.client.post(reverse('candidate:notifications_read_all'), {'next': 'https://evil.example/'})
        self.assertEqual(CandidateNotification.objects.filter(user=self.candidate_a, is_read=False).count(), 0)

        self.client.force_login(self.employer_a)
        emp_p1 = self.client.get(reverse('employer:notifications'))
        self.assertEqual(emp_p1.status_code, 200)
        self.assertTrue(emp_p1.context['page_obj'].has_next())
        self.assertContains(emp_p1, reverse('employer:job_edit', args=[self.job.pk]))
        self.assertEqual(emp_p1.context['unread_notifications_count'], 7)

        self.client.post(reverse('employer:notifications_read_all'))
        self.assertEqual(CandidateNotification.objects.filter(user=self.employer_a, is_read=False).count(), 0)


class OfficialLogoIntegrationTests(TestCase):
    """Verify official Talinkra logo and favicon appear across public, auth, and dashboard templates."""

    LOGO_SRC = '/static/images/branding/talinkra-logo.png'

    def setUp(self):
        self.candidate = User.objects.create_user(
            username='logo_candidate',
            email='logo_candidate@example.com',
            password='safe-password-123',
        )
        UserProfile.objects.create(user=self.candidate, role=UserProfile.Role.CANDIDATE)

        self.employer = User.objects.create_user(
            username='logo_employer',
            email='logo_employer@example.com',
            password='safe-password-123',
        )
        UserProfile.objects.create(user=self.employer, role=UserProfile.Role.EMPLOYER)

        self.admin_user = User.objects.create_user(
            username='logo_admin',
            email='logo_admin@example.com',
            password='safe-password-123',
            is_staff=True,
            is_superuser=True,
        )

    def test_public_pages_render_official_logo_and_favicon(self):
        resp = self.client.get(reverse('core:home'))
        self.assertEqual(resp.status_code, 200)
        # Favicon + Navbar desktop + Navbar mobile offcanvas + Footer = at least 4 references
        self.assertContains(resp, f'<link rel="icon" type="image/png" href="{self.LOGO_SRC}">')
        self.assertContains(resp, self.LOGO_SRC, count=6)
        self.assertNotContains(resp, 'talinkra-mark.svg')
        self.assertNotContains(resp, 'favicon.svg')

    def test_auth_and_password_reset_pages_render_official_logo(self):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode

        uid = urlsafe_base64_encode(force_bytes(self.candidate.pk))
        token = default_token_generator.make_token(self.candidate)

        urls = [
            reverse('accounts:login'),
            f"{reverse('accounts:register')}?role=candidate",
            f"{reverse('accounts:register')}?role=employer",
            reverse('accounts:password_reset'),
            reverse('accounts:password_reset_done'),
            reverse('accounts:password_reset_complete'),
        ]
        for url in urls:
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                self.assertContains(resp, 'brand-logo--auth')
                self.assertContains(resp, self.LOGO_SRC)

        confirm_url = reverse('accounts:password_reset_confirm', kwargs={'uidb64': uid, 'token': token})
        confirm_resp = self.client.get(confirm_url, follow=True)
        self.assertEqual(confirm_resp.status_code, 200)
        self.assertContains(confirm_resp, 'brand-logo--auth')
        self.assertContains(confirm_resp, self.LOGO_SRC)

    def test_dashboard_sidebars_render_official_logo_and_favicon(self):
        dashboard_cases = [
            (self.candidate, reverse('candidate:dashboard')),
            (self.employer, reverse('employer:dashboard')),
            (self.admin_user, reverse('admin_dashboard:overview')),
        ]
        for user, url in dashboard_cases:
            with self.subTest(url=url):
                self.client.force_login(user)
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                self.assertContains(resp, f'<link rel="icon" type="image/png" href="{self.LOGO_SRC}">')
                self.assertContains(resp, 'brand-logo--sidebar')
                self.assertContains(resp, self.LOGO_SRC)
                self.assertNotContains(resp, 'talinkra-mark.svg')
                self.assertNotContains(resp, 'favicon.svg')

