from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile
from companies.models import Company
from .models import Job, JobCategory

User = get_user_model()


class EmployerJobManagementTests(TestCase):
    """Milestone 5 tests: employer job CRUD, status transitions, validation, and ownership isolation."""

    def setUp(self):
        self.employer_a = User.objects.create_user(
            username='job_emp_a',
            email='emp_a@northstar.io',
            password='EmployerPass2026!',
        )
        self.company_a = Company.objects.create(
            owner=self.employer_a,
            name='Northstar Labs',
            industry='Software',
            location='Austin, TX',
        )
        UserProfile.objects.create(
            user=self.employer_a,
            role=UserProfile.Role.EMPLOYER,
            company=self.company_a,
            company_name=self.company_a.name,
        )

        self.employer_b = User.objects.create_user(
            username='job_emp_b',
            email='emp_b@other.io',
            password='EmployerPass2026!',
        )
        self.company_b = Company.objects.create(
            owner=self.employer_b,
            name='OtherCorp',
            industry='Finance',
            location='Chicago, IL',
        )
        UserProfile.objects.create(
            user=self.employer_b,
            role=UserProfile.Role.EMPLOYER,
            company=self.company_b,
            company_name=self.company_b.name,
        )

        self.candidate = User.objects.create_user(
            username='job_cand',
            email='cand@example.com',
            password='CandidatePass2026!',
        )
        UserProfile.objects.create(user=self.candidate, role=UserProfile.Role.CANDIDATE)

        self.category = JobCategory.objects.get(slug='software-it')
        self.jobs_url = reverse('employer:jobs')
        self.create_url = reverse('employer:job_create')

    def test_employer_job_permissions(self):
        # Anonymous -> 302 login
        for url in (self.jobs_url, self.create_url):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302)
            self.assertIn(reverse('accounts:login'), resp['Location'])

        # Candidate -> 403
        self.client.force_login(self.candidate)
        self.assertEqual(self.client.get(self.jobs_url).status_code, 403)
        self.assertEqual(self.client.get(self.create_url).status_code, 403)

    def test_employer_can_create_edit_status_toggle_and_delete_own_job(self):
        self.client.force_login(self.employer_a)
        future_deadline = (timezone.localdate() + timedelta(days=14)).isoformat()

        # Validation: salary_max < salary_min and past deadline rejected
        bad_resp = self.client.post(
            self.create_url,
            {
                'title': 'Senior Django Developer',
                'category': self.category.pk,
                'location': '',
                'work_mode': Job.WorkMode.HYBRID,
                'employment_type': Job.EmploymentType.FULL_TIME,
                'experience_level': Job.ExperienceLevel.SENIOR,
                'salary_min': 120000,
                'salary_max': 90000,
                'salary_currency': 'USD',
                'application_deadline': (timezone.localdate() - timedelta(days=1)).isoformat(),
                'status': Job.Status.PUBLISHED,
                'description': 'Build reliable Django backends.',
            },
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertContains(bad_resp, 'Location is required for Hybrid and On-site positions.')
        self.assertContains(bad_resp, 'Maximum salary must be greater than or equal to minimum salary.')
        self.assertContains(bad_resp, 'Published jobs cannot have an application deadline in the past.')
        self.assertEqual(Job.objects.count(), 0)

        # Create valid Draft job (company cannot be spoofed)
        create_resp = self.client.post(
            self.create_url,
            {
                'title': 'Senior Django Developer',
                'category': self.category.pk,
                'company': self.company_b.pk,
                'location': 'Austin, TX',
                'work_mode': Job.WorkMode.HYBRID,
                'employment_type': Job.EmploymentType.FULL_TIME,
                'experience_level': Job.ExperienceLevel.SENIOR,
                'salary_min': 100000,
                'salary_max': 135000,
                'salary_currency': 'USD',
                'application_deadline': future_deadline,
                'status': Job.Status.DRAFT,
                'required_skills': 'Python, Django, PostgreSQL',
                'description': 'Build scalable backend services.',
                'responsibilities': 'Design APIs and mentor engineers.',
                'qualifications': '5+ years with Python and Django.',
            },
        )
        self.assertRedirects(create_resp, self.jobs_url)
        job = Job.objects.get(title='Senior Django Developer')
        self.assertEqual(job.company, self.company_a)
        self.assertEqual(job.status, Job.Status.DRAFT)
        self.assertFalse(job.is_active)

        # Draft job is hidden from public listings and detail pages
        self.assertEqual(self.client.get(reverse('jobs:detail_by_id', args=[job.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('jobs:list')), job.title)

        # Publish via status action
        pub_resp = self.client.post(
            reverse('employer:job_status', args=[job.pk]),
            {'status': Job.Status.PUBLISHED},
        )
        self.assertRedirects(pub_resp, self.jobs_url)
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.PUBLISHED)
        self.assertTrue(job.is_active)
        self.assertEqual(self.client.get(reverse('jobs:detail_by_id', args=[job.pk])).status_code, 200)

        # Edit job
        edit_resp = self.client.post(
            reverse('employer:job_edit', args=[job.pk]),
            {
                'title': 'Lead Django Developer',
                'category': self.category.pk,
                'location': 'Remote',
                'work_mode': Job.WorkMode.REMOTE,
                'employment_type': Job.EmploymentType.FULL_TIME,
                'experience_level': Job.ExperienceLevel.LEAD,
                'salary_min': 125000,
                'salary_max': 155000,
                'salary_currency': 'USD',
                'application_deadline': future_deadline,
                'status': Job.Status.PUBLISHED,
                'required_skills': 'Python, Django, Architecture',
                'description': 'Lead backend engineering.',
                'responsibilities': 'Architect services.',
                'qualifications': '7+ years experience.',
            },
        )
        self.assertRedirects(edit_resp, self.jobs_url)
        job.refresh_from_db()
        self.assertEqual(job.title, 'Lead Django Developer')
        self.assertEqual(job.work_mode, Job.WorkMode.REMOTE)
        self.assertTrue(job.is_remote)

        # Deactivate & Close
        self.client.post(reverse('employer:job_status', args=[job.pk]), {'status': Job.Status.INACTIVE})
        job.refresh_from_db()
        self.assertFalse(job.is_active)
        self.assertEqual(self.client.get(reverse('jobs:detail_by_id', args=[job.pk])).status_code, 404)

        self.client.post(reverse('employer:job_status', args=[job.pk]), {'status': Job.Status.CLOSED})
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.CLOSED)

        # Delete confirmation GET + POST
        del_get = self.client.get(reverse('employer:job_delete', args=[job.pk]))
        self.assertEqual(del_get.status_code, 200)
        self.assertContains(del_get, 'Lead Django Developer')

        del_post = self.client.post(reverse('employer:job_delete', args=[job.pk]))
        self.assertRedirects(del_post, self.jobs_url)
        self.assertFalse(Job.objects.filter(pk=job.pk).exists())

    def test_employer_cannot_edit_status_or_delete_another_companys_job(self):
        other_job = Job.objects.create(
            title='OtherCorp Private Job',
            company=self.company_b,
            category=self.category,
            location='Chicago, IL',
            description='Owned by OtherCorp.',
            status=Job.Status.PUBLISHED,
        )

        self.client.force_login(self.employer_a)
        self.assertNotContains(self.client.get(self.jobs_url), 'OtherCorp Private Job')
        self.assertEqual(self.client.get(reverse('employer:job_edit', args=[other_job.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('employer:job_edit', args=[other_job.pk]), {'title': 'Hijack'}).status_code, 404)
        self.assertEqual(self.client.get(reverse('employer:job_delete', args=[other_job.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('employer:job_delete', args=[other_job.pk])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse('employer:job_status', args=[other_job.pk]), {'status': Job.Status.CLOSED}).status_code,
            404,
        )
        other_job.refresh_from_db()
        self.assertEqual(other_job.status, Job.Status.PUBLISHED)


class PublicJobSearchAndFilterTests(TestCase):
    """Milestone 7 tests: public job search, combined filters, pagination, and visibility rules."""

    def setUp(self):
        self.company_a = Company.objects.create(
            name='Northstar Labs',
            industry='Software',
            location='Austin, TX',
        )
        self.company_b = Company.objects.create(
            name='PixelCraft Studio',
            industry='Design',
            location='New York, NY',
        )
        self.software_cat = JobCategory.objects.get(slug='software-it')
        self.design_cat = JobCategory.objects.get(slug='design-creative')

        self.django_job = Job.objects.create(
            title='Backend Django Engineer',
            company=self.company_a,
            category=self.software_cat,
            location='Austin, TX',
            work_mode=Job.WorkMode.REMOTE,
            employment_type=Job.EmploymentType.FULL_TIME,
            experience_level=Job.ExperienceLevel.SENIOR,
            salary_min=110000,
            salary_max=140000,
            required_skills='Python, Django, PostgreSQL',
            description='Build recruitment APIs.',
            responsibilities='API architecture.',
            qualifications='5+ years Python.',
            application_deadline=timezone.localdate() + timedelta(days=20),
            status=Job.Status.PUBLISHED,
        )
        self.design_job = Job.objects.create(
            title='UI/UX Product Designer',
            company=self.company_b,
            category=self.design_cat,
            location='New York, NY',
            work_mode=Job.WorkMode.HYBRID,
            employment_type=Job.EmploymentType.CONTRACT,
            experience_level=Job.ExperienceLevel.MID,
            salary_min=70000,
            salary_max=90000,
            required_skills='Figma, Prototyping',
            description='Craft modern SaaS interfaces.',
            status=Job.Status.PUBLISHED,
        )
        self.draft_job = Job.objects.create(
            title='Hidden Draft Role',
            company=self.company_a,
            category=self.software_cat,
            location='Austin, TX',
            description='Not published yet.',
            status=Job.Status.DRAFT,
        )
        self.inactive_job = Job.objects.create(
            title='Hidden Inactive Role',
            company=self.company_a,
            category=self.software_cat,
            location='Austin, TX',
            description='Paused.',
            status=Job.Status.INACTIVE,
        )
        self.expired_job = Job.objects.create(
            title='Expired Deadline Role',
            company=self.company_a,
            category=self.software_cat,
            location='Austin, TX',
            description='Deadline passed.',
            application_deadline=timezone.localdate() - timedelta(days=2),
            status=Job.Status.PUBLISHED,
        )
        self.list_url = reverse('jobs:list')

    def test_search_by_title_company_location_and_combined_filters(self):
        # Search by title
        r_title = self.client.get(self.list_url, {'q': 'django'})
        self.assertContains(r_title, self.django_job.title)
        self.assertNotContains(r_title, self.design_job.title)

        # Search by company name
        r_company = self.client.get(self.list_url, {'q': 'PixelCraft'})
        self.assertContains(r_company, self.design_job.title)
        self.assertNotContains(r_company, self.django_job.title)

        # Search by location
        r_loc = self.client.get(self.list_url, {'location': 'New York'})
        self.assertContains(r_loc, self.design_job.title)
        self.assertNotContains(r_loc, self.django_job.title)

        # Combined filters
        r_combo = self.client.get(
            self.list_url,
            {
                'category': 'software-it',
                'work_mode': Job.WorkMode.REMOTE,
                'employment_type': Job.EmploymentType.FULL_TIME,
                'experience_level': Job.ExperienceLevel.SENIOR,
                'salary_min': '100000',
                'salary_max': '150000',
            },
        )
        self.assertEqual(r_combo.status_code, 200)
        self.assertContains(r_combo, self.django_job.title)
        self.assertNotContains(r_combo, self.design_job.title)

        # Non-published and expired jobs are excluded
        r_all = self.client.get(self.list_url)
        self.assertNotContains(r_all, self.draft_job.title)
        self.assertNotContains(r_all, self.inactive_job.title)
        self.assertNotContains(r_all, self.expired_job.title)

        # Empty search results
        r_empty = self.client.get(self.list_url, {'q': 'NoSuchSkillXYZ'})
        self.assertEqual(r_empty.status_code, 200)
        self.assertContains(r_empty, 'No matching jobs found')

    def test_pagination_preserves_active_filters_and_job_detail_by_id(self):
        for i in range(11):
            Job.objects.create(
                title=f'Python Developer {i}',
                company=self.company_a,
                category=self.software_cat,
                location='Austin, TX',
                work_mode=Job.WorkMode.REMOTE,
                description='Paginated Python role.',
                status=Job.Status.PUBLISHED,
            )

        p1 = self.client.get(self.list_url, {'q': 'Python', 'work_mode': 'remote'})
        self.assertEqual(p1.status_code, 200)
        self.assertTrue(p1.context['page_obj'].has_next())
        self.assertIn('q=Python', p1.context['pagination_query'])
        self.assertIn('work_mode=remote', p1.context['pagination_query'])

        p2 = self.client.get(self.list_url, {'q': 'Python', 'work_mode': 'remote', 'page': 2})
        self.assertEqual(p2.status_code, 200)
        self.assertEqual(p2.context['page_obj'].number, 2)

        # Job detail by numeric ID works for published eligible jobs and 404s for non-eligible
        detail_resp = self.client.get(reverse('jobs:detail_by_id', args=[self.django_job.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, 'API architecture.')
        self.assertContains(detail_resp, '5+ years Python.')

        for hidden in (self.draft_job, self.inactive_job, self.expired_job):
            self.assertEqual(
                self.client.get(reverse('jobs:detail_by_id', args=[hidden.pk])).status_code,
                404,
            )
