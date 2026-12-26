from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import UserProfile
from companies.models import Company
from jobs.models import Job, JobApplication, JobCategory

User = get_user_model()


class EmployerDashboardTests(TestCase):
    """Verify Milestone 4 Employer Dashboard routing, live DB statistics, isolation, and security."""

    def setUp(self):
        self.dashboard_url = reverse('employer:dashboard')
        self.legacy_dashboard_url = reverse('accounts:employer_dashboard')

        self.employer_a = User.objects.create_user(
            username='emp_alpha',
            email='alpha@northstar.io',
            password='EmployerPass2026!',
            first_name='Alice',
            last_name='Owner',
        )
        self.company_a = Company.objects.create(
            owner=self.employer_a,
            name='Northstar Labs',
            industry='Software Engineering',
            location='Austin, TX',
        )
        UserProfile.objects.create(
            user=self.employer_a,
            role=UserProfile.Role.EMPLOYER,
            company=self.company_a,
            company_name=self.company_a.name,
        )

        self.employer_b = User.objects.create_user(
            username='emp_beta',
            email='beta@othercorp.io',
            password='EmployerPass2026!',
            first_name='Bob',
            last_name='Manager',
        )
        self.company_b = Company.objects.create(
            owner=self.employer_b,
            name='OtherCorp',
            industry='Finance',
            location='New York, NY',
        )
        UserProfile.objects.create(
            user=self.employer_b,
            role=UserProfile.Role.EMPLOYER,
            company=self.company_b,
            company_name=self.company_b.name,
        )

        self.employer_no_company = User.objects.create_user(
            username='emp_empty',
            email='empty@newbiz.io',
            password='EmployerPass2026!',
            first_name='Nora',
            last_name='Starter',
        )
        UserProfile.objects.create(
            user=self.employer_no_company,
            role=UserProfile.Role.EMPLOYER,
        )

        self.candidate = User.objects.create_user(
            username='cand_1',
            email='cand1@example.com',
            password='CandidatePass2026!',
            first_name='Alex',
            last_name='Morgan',
        )
        UserProfile.objects.create(user=self.candidate, role=UserProfile.Role.CANDIDATE)

        self.candidate_2 = User.objects.create_user(
            username='cand_2',
            email='cand2@example.com',
            password='CandidatePass2026!',
            first_name='Sam',
            last_name='Rivera',
        )
        UserProfile.objects.create(user=self.candidate_2, role=UserProfile.Role.CANDIDATE)

        self.category = JobCategory.objects.get(slug='software-it')

    def test_employer_dashboard_permissions_and_role_isolation(self):
        # Anonymous users redirect to login
        for url in (self.dashboard_url, self.legacy_dashboard_url):
            with self.subTest(user='anon', url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 302)
                self.assertIn(reverse('accounts:login'), resp['Location'])

        # Candidate users receive 403 Forbidden
        self.client.force_login(self.candidate)
        self.assertEqual(self.client.get(self.dashboard_url).status_code, 403)
        self.assertEqual(self.client.get(self.legacy_dashboard_url).status_code, 403)

        # Staff users without employer role receive 403 Forbidden
        staff_user = User.objects.create_user(
            username='staff_no_emp',
            email='staff@talinkra.com',
            password='StaffPass2026!',
            is_staff=True,
        )
        self.client.force_login(staff_user)
        self.assertEqual(self.client.get(self.dashboard_url).status_code, 403)
        self.assertEqual(self.client.get(self.legacy_dashboard_url).status_code, 403)

    def test_employer_dashboard_displays_real_database_statistics_and_isolation(self):
        # Company A jobs: 2 active, 1 inactive (total 3)
        job_a1 = Job.objects.create(
            title='Senior Django Engineer',
            company=self.company_a,
            category=self.category,
            location='Austin, TX',
            description='Build Talinkra APIs.',
            is_active=True,
        )
        job_a2 = Job.objects.create(
            title='Frontend Engineer',
            company=self.company_a,
            category=self.category,
            location='Remote',
            is_remote=True,
            description='Build UI components.',
            is_active=True,
        )
        Job.objects.create(
            title='Archived QA Role',
            company=self.company_a,
            category=self.category,
            location='Austin, TX',
            description='Closed listing.',
            is_active=False,
        )

        # Company B job (must NOT leak into Company A dashboard)
        job_b1 = Job.objects.create(
            title='Secret OtherCorp Analyst',
            company=self.company_b,
            category=self.category,
            location='New York, NY',
            description='Private OtherCorp role.',
            is_active=True,
        )

        # Applications for Company A: 1 reviewing, 1 shortlisted, 1 applied (total 3)
        JobApplication.objects.create(
            job=job_a1,
            applicant=self.candidate,
            status=JobApplication.Status.REVIEWING,
        )
        JobApplication.objects.create(
            job=job_a1,
            applicant=self.candidate_2,
            status=JobApplication.Status.SHORTLISTED,
        )
        JobApplication.objects.create(
            job=job_a2,
            applicant=self.candidate,
            status=JobApplication.Status.APPLIED,
        )

        # Application for Company B (must NOT leak into Company A stats)
        JobApplication.objects.create(
            job=job_b1,
            applicant=self.candidate,
            status=JobApplication.Status.SHORTLISTED,
        )

        self.client.force_login(self.employer_a)
        resp = self.client.get(self.dashboard_url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['total_jobs_count'], 3)
        self.assertEqual(resp.context['active_jobs_count'], 2)
        self.assertEqual(resp.context['total_applications_count'], 3)
        self.assertEqual(resp.context['under_review_count'], 1)
        self.assertEqual(resp.context['shortlisted_count'], 1)

        self.assertContains(resp, 'Northstar Labs')
        self.assertContains(resp, 'Senior Django Engineer')
        self.assertContains(resp, 'Alex Morgan')
        self.assertNotContains(resp, 'Secret OtherCorp Analyst')
        self.assertNotContains(resp, 'OtherCorp')

        # Backward-compatible legacy route renders the exact same dashboard
        legacy_resp = self.client.get(self.legacy_dashboard_url)
        self.assertEqual(legacy_resp.status_code, 200)
        self.assertEqual(legacy_resp.context['total_jobs_count'], 3)

    def test_employer_without_company_sees_honest_zero_stats_and_onboarding_cta(self):
        # Even if other companies have jobs/apps, employer without an owned company sees 0
        other_job = Job.objects.create(
            title='External Job',
            company=self.company_a,
            category=self.category,
            location='Austin, TX',
            description='External.',
            is_active=True,
        )
        JobApplication.objects.create(job=other_job, applicant=self.candidate)

        self.client.force_login(self.employer_no_company)
        resp = self.client.get(self.dashboard_url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['total_jobs_count'], 0)
        self.assertEqual(resp.context['active_jobs_count'], 0)
        self.assertEqual(resp.context['total_applications_count'], 0)
        self.assertEqual(resp.context['under_review_count'], 0)
        self.assertEqual(resp.context['shortlisted_count'], 0)
        self.assertContains(resp, 'Register Your Company')
        self.assertContains(resp, reverse('employer_company:register'))
        self.assertNotContains(resp, 'External Job')
