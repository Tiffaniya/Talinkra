import io
import shutil
import tempfile
from datetime import date

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from companies.models import Company
from jobs.models import Job, JobApplication, JobCategory, SavedJob
from .models import (
    CandidateEducation,
    CandidateExperience,
    CandidateNotification,
    CandidateProfile,
    CandidateSkill,
    UserProfile,
)

User = get_user_model()


def _make_pdf_bytes(content=b'Talinkra Resume'):
    return b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%' + content + b'\n%%EOF\n'


def _make_png_bytes():
    buf = io.BytesIO()
    Image.new('RGB', (40, 40), color=(36, 107, 253)).save(buf, format='PNG')
    return buf.getvalue()


class CandidateDashboardTests(TestCase):
    """Comprehensive tests for the Talinkra Job Seeker Dashboard, security, and workflows."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.temp_media_dir = tempfile.mkdtemp(prefix='talinkra_media_')
        cls.temp_private_dir = tempfile.mkdtemp(prefix='talinkra_private_')
        cls.storage_override = override_settings(
            MEDIA_ROOT=cls.temp_media_dir,
            PRIVATE_MEDIA_ROOT=cls.temp_private_dir,
        )
        cls.storage_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls.storage_override.disable()
        shutil.rmtree(cls.temp_media_dir, ignore_errors=True)
        shutil.rmtree(cls.temp_private_dir, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.candidate = User.objects.create_user(
            username='alex_cand',
            email='alex@example.com',
            password='CandidatePass2026!',
            first_name='Alex',
            last_name='Morgan',
        )
        UserProfile.objects.create(
            user=self.candidate,
            role=UserProfile.Role.CANDIDATE,
            phone_number='+1 555 234 5678',
        )

        self.other_candidate = User.objects.create_user(
            username='sam_other',
            email='sam@example.com',
            password='OtherPass2026!',
            first_name='Sam',
            last_name='Rivera',
        )
        UserProfile.objects.create(
            user=self.other_candidate,
            role=UserProfile.Role.CANDIDATE,
        )

        self.employer = User.objects.create_user(
            username='jordan_emp',
            email='jordan@northstar.io',
            password='EmployerPass2026!',
            first_name='Jordan',
            last_name='Lee',
        )
        self.company = Company.objects.create(
            name='Northstar Labs',
            industry='Software Engineering',
            location='Austin, TX',
        )
        UserProfile.objects.create(
            user=self.employer,
            role=UserProfile.Role.EMPLOYER,
            company=self.company,
            company_name=self.company.name,
        )

        self.software_cat = JobCategory.objects.get(slug='software-it')
        self.design_cat = JobCategory.objects.get(slug='design-creative')

        self.active_job = Job.objects.create(
            title='Backend Python Django Developer',
            company=self.company,
            category=self.software_cat,
            location='Austin, TX',
            is_remote=True,
            employment_type=Job.EmploymentType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID,
            salary_min=95000,
            salary_max=125000,
            description='Build Django web applications and APIs.',
            required_skills='Python, Django, PostgreSQL',
            is_active=True,
        )
        self.second_job = Job.objects.create(
            title='Product UI Designer',
            company=self.company,
            category=self.design_cat,
            location='New York, NY',
            is_remote=False,
            employment_type=Job.EmploymentType.CONTRACT,
            experience_level=Job.ExperienceLevel.SENIOR,
            salary_min=70000,
            salary_max=85000,
            description='Design intuitive recruitment dashboards.',
            required_skills='Figma, UI Design, CSS',
            is_active=True,
        )
        self.closed_job = Job.objects.create(
            title='Closed Legacy Role',
            company=self.company,
            category=self.software_cat,
            location='Chicago, IL',
            description='This position is closed.',
            is_active=False,
        )

    # 1. Candidate dashboard access & real statistics
    def test_candidate_dashboard_access_and_real_stats(self):
        self.client.force_login(self.candidate)
        CandidateSkill.objects.create(user=self.candidate, name='Django')
        SavedJob.objects.create(user=self.candidate, job=self.second_job)
        app = JobApplication.objects.create(
            job=self.active_job,
            applicant=self.candidate,
            status=JobApplication.Status.REVIEWING,
        )

        response = self.client.get(reverse('candidate:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Alex Morgan')
        self.assertEqual(response.context['total_applications_count'], 1)
        self.assertEqual(response.context['saved_jobs_count'], 1)
        self.assertEqual(response.context['under_review_count'], 1)
        self.assertEqual(response.context['interview_count'], 0)
        self.assertGreater(response.context['completion']['percentage'], 0)
        self.assertIn(app, response.context['recent_applications'])

    # 2. Anonymous user redirect across candidate endpoints
    def test_anonymous_user_redirected_to_login(self):
        protected_urls = [
            reverse('candidate:dashboard'),
            reverse('candidate:profile'),
            reverse('candidate:resume'),
            reverse('candidate:skills'),
            reverse('candidate:experience'),
            reverse('candidate:jobs'),
            reverse('candidate:saved_jobs'),
            reverse('candidate:applications'),
            reverse('candidate:notifications'),
        ]
        login_url = reverse('accounts:login')
        for url in protected_urls:
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 302)
                self.assertIn(login_url, resp['Location'])

    # 3. Employer denied candidate dashboard access
    def test_employer_denied_candidate_dashboard_access(self):
        self.client.force_login(self.employer)
        protected_urls = [
            reverse('candidate:dashboard'),
            reverse('candidate:profile'),
            reverse('candidate:resume'),
            reverse('candidate:skills'),
            reverse('candidate:experience'),
            reverse('candidate:jobs'),
            reverse('candidate:saved_jobs'),
            reverse('candidate:applications'),
            reverse('candidate:notifications'),
        ]
        for url in protected_urls:
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 403)

    # 4. Profile update & photo upload/removal
    def test_profile_update_and_photo_lifecycle(self):
        self.client.force_login(self.candidate)
        photo = SimpleUploadedFile('avatar.png', _make_png_bytes(), content_type='image/png')

        resp = self.client.post(
            reverse('candidate:profile'),
            {
                'full_name': 'Alexandria Morgan',
                'email': 'alexandria@example.com',
                'phone_number': '+1 555 999 0000',
                'headline': 'Senior Django Backend Engineer',
                'location': 'Austin, TX',
                'about': 'Building reliable Python web platforms.',
                'linkedin_url': 'https://linkedin.com/in/alexandria-morgan',
                'portfolio_url': 'https://alexandria.dev',
                'github_url': 'https://github.com/alexandria',
                'profile_photo': photo,
            },
        )
        self.assertRedirects(resp, reverse('candidate:profile'))

        self.candidate.refresh_from_db()
        self.candidate.profile.refresh_from_db()
        cp = CandidateProfile.objects.get(user=self.candidate)
        self.assertEqual(self.candidate.first_name, 'Alexandria')
        self.assertEqual(self.candidate.last_name, 'Morgan')
        self.assertEqual(self.candidate.email, 'alexandria@example.com')
        self.assertEqual(self.candidate.profile.phone_number, '+1 555 999 0000')
        self.assertEqual(cp.headline, 'Senior Django Backend Engineer')
        self.assertEqual(cp.location, 'Austin, TX')
        self.assertEqual(cp.linkedin_url, 'https://linkedin.com/in/alexandria-morgan')
        self.assertEqual(cp.portfolio_url, 'https://alexandria.dev')
        self.assertEqual(cp.github_url, 'https://github.com/alexandria')
        self.assertTrue(bool(cp.profile_photo))

        # Invalid photo upload is rejected and existing photo preserved
        bad_photo = SimpleUploadedFile('bad.txt', b'not an image', content_type='text/plain')
        bad_photo_resp = self.client.post(
            reverse('candidate:profile'),
            {
                'full_name': 'Alexandria Morgan',
                'email': 'alexandria@example.com',
                'profile_photo': bad_photo,
            },
        )
        self.assertEqual(bad_photo_resp.status_code, 200)
        self.assertContains(bad_photo_resp, 'Profile photo must be a JPG, PNG, or WebP image.')

        # Add valid experience with responsibilities and description
        exp_resp = self.client.post(
            reverse('candidate:experience'),
            {
                'job_title': 'Backend Engineer',
                'company_name': 'Northstar Labs',
                'employment_type': 'full_time',
                'start_date': '2023-01-15',
                'is_current': 'on',
                'responsibilities': 'Maintain Django services and PostgreSQL schemas.',
                'description': 'Improved API latency by 30%.',
            },
        )
        self.assertRedirects(exp_resp, reverse('candidate:experience'))
        exp = CandidateExperience.objects.get(user=self.candidate)
        self.assertEqual(exp.responsibilities, 'Maintain Django services and PostgreSQL schemas.')
        self.assertIsNone(exp.end_date)

        # Remove photo
        remove_resp = self.client.post(reverse('candidate:profile_remove_photo'))
        self.assertRedirects(remove_resp, reverse('candidate:profile'))
        cp.refresh_from_db()
        self.assertFalse(bool(cp.profile_photo))

    # 5. Profile, skills, education, experience ownership
    def test_profile_and_record_ownership_enforced(self):
        other_skill = CandidateSkill.objects.create(user=self.other_candidate, name='Rust')
        other_edu = CandidateEducation.objects.create(
            user=self.other_candidate,
            qualification='BSc',
            institution='State University',
            field_of_study='CS',
            start_year=2018,
            end_year=2022,
        )
        other_exp = CandidateExperience.objects.create(
            user=self.other_candidate,
            job_title='Intern',
            company_name='Acme',
            start_date=date(2022, 1, 1),
            end_date=date(2022, 6, 1),
        )

        self.client.force_login(self.candidate)
        self.assertEqual(
            self.client.get(reverse('candidate:skill_edit', args=[other_skill.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse('candidate:skill_delete', args=[other_skill.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('candidate:education_edit', args=[other_edu.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse('candidate:education_delete', args=[other_edu.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('candidate:experience_edit', args=[other_exp.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse('candidate:experience_delete', args=[other_exp.pk])).status_code,
            404,
        )

        # Duplicate skill prevention & experience date range validation
        CandidateSkill.objects.create(user=self.candidate, name='Python')
        dup_resp = self.client.post(
            reverse('candidate:skills'),
            {'action': 'add_skill', 'name': 'python', 'proficiency': 'expert'},
        )
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, 'already added')
        self.assertEqual(CandidateSkill.objects.filter(user=self.candidate).count(), 1)

        bad_exp_resp = self.client.post(
            reverse('candidate:experience'),
            {
                'job_title': 'Developer',
                'company_name': 'Lab',
                'employment_type': 'full_time',
                'start_date': '2024-05-01',
                'end_date': '2023-01-01',
            },
        )
        self.assertEqual(bad_exp_resp.status_code, 200)
        self.assertContains(bad_exp_resp, 'End date cannot be earlier than start date.')

    # 6. Resume upload validation & protected access
    def test_resume_upload_validation_and_private_serving(self):
        self.client.force_login(self.candidate)

        # Reject non-PDF extension
        bad_ext = SimpleUploadedFile('resume.txt', b'hello', content_type='text/plain')
        r1 = self.client.post(reverse('candidate:resume'), {'resume': bad_ext})
        self.assertEqual(r1.status_code, 200)
        self.assertContains(r1, 'Only PDF (.pdf) files are accepted')

        # Reject spoofed PDF (wrong magic bytes)
        fake_pdf = SimpleUploadedFile('malicious.pdf', b'<script>alert(1)</script>', content_type='application/pdf')
        r2 = self.client.post(reverse('candidate:resume'), {'resume': fake_pdf})
        self.assertEqual(r2.status_code, 200)
        self.assertContains(r2, 'not a valid PDF document')

        # Reject oversized PDF (> 5MB)
        huge_pdf = SimpleUploadedFile('huge.pdf', b'%PDF-' + (b'0' * (5 * 1024 * 1024 + 10)), content_type='application/pdf')
        r3 = self.client.post(reverse('candidate:resume'), {'resume': huge_pdf})
        self.assertEqual(r3.status_code, 200)
        self.assertContains(r3, '5 MB or smaller')

        # Accept valid PDF
        good_pdf = SimpleUploadedFile('Alex_Morgan_CV.pdf', _make_pdf_bytes(), content_type='application/pdf')
        r4 = self.client.post(reverse('candidate:resume'), {'resume': good_pdf})
        self.assertRedirects(r4, reverse('candidate:resume'))

        cp = CandidateProfile.objects.get(user=self.candidate)
        self.assertTrue(cp.has_resume)
        self.assertEqual(cp.resume_original_name, 'Alex_Morgan_CV.pdf')
        self.assertNotIn('Alex_Morgan_CV', cp.resume.name)
        self.assertTrue(cp.resume.name.endswith('.pdf'))

        # Candidate can view & download own resume
        view_resp = self.client.get(reverse('candidate:resume_view'))
        self.assertEqual(view_resp.status_code, 200)
        self.assertEqual(view_resp['Content-Type'], 'application/pdf')
        view_resp.close()

        # Other candidate gets 404 (no resume of their own) when calling resume_view
        self.client.force_login(self.other_candidate)
        self.assertEqual(self.client.get(reverse('candidate:resume_view')).status_code, 404)

    # 7. Job search inside candidate workspace
    def test_candidate_job_search_filters_and_sorting(self):
        self.client.force_login(self.candidate)
        url = reverse('candidate:jobs')

        r_kw = self.client.get(url, {'q': 'Django', 'location': 'Remote'})
        self.assertEqual(r_kw.status_code, 200)
        self.assertContains(r_kw, self.active_job.title)
        self.assertNotContains(r_kw, self.second_job.title)
        self.assertNotContains(r_kw, self.closed_job.title)

        r_salary = self.client.get(url, {'salary_min': '90000'})
        self.assertContains(r_salary, self.active_job.title)
        self.assertNotContains(r_salary, self.second_job.title)

        r_type = self.client.get(url, {'employment_type': 'contract'})
        self.assertContains(r_type, self.second_job.title)
        self.assertNotContains(r_type, self.active_job.title)

    # 8 & 9. Apply for job, closed-job rejection, and duplicate application prevention
    def test_apply_for_job_and_duplicate_and_closed_prevention(self):
        self.client.force_login(self.candidate)
        cp, _ = CandidateProfile.objects.get_or_create(user=self.candidate)
        cp.resume.save(
            'saved.pdf',
            SimpleUploadedFile('saved.pdf', _make_pdf_bytes(), content_type='application/pdf'),
        )
        cp.resume_original_name = 'My_Saved_CV.pdf'
        cp.save()

        # Cannot apply to closed job
        closed_resp = self.client.post(
            reverse('candidate:job_apply', args=[self.closed_job.slug]),
            {'resume_choice': 'existing'},
        )
        self.assertEqual(closed_resp.status_code, 400)
        self.assertEqual(JobApplication.objects.count(), 0)

        # Valid application using saved resume (and ensure forged applicant/status POST fields are ignored)
        apply_resp = self.client.post(
            reverse('candidate:job_apply', args=[self.active_job.slug]),
            {
                'resume_choice': 'existing',
                'cover_letter': 'Excited to contribute to Northstar Labs.',
                'applicant': self.other_candidate.pk,
                'status': JobApplication.Status.HIRED,
            },
        )
        self.assertEqual(JobApplication.objects.count(), 1)
        app = JobApplication.objects.get(job=self.active_job, applicant=self.candidate)
        self.assertRedirects(apply_resp, reverse('candidate:application_detail', args=[app.pk]))
        self.assertEqual(app.status, JobApplication.Status.APPLIED)
        self.assertEqual(app.resume_original_name, 'My_Saved_CV.pdf')

        # Candidate can download their own application resume; other candidate gets 404
        own_resume_resp = self.client.get(reverse('candidate:application_resume', args=[app.pk]))
        self.assertEqual(own_resume_resp.status_code, 200)
        self.assertEqual(own_resume_resp['Content-Type'], 'application/pdf')
        own_resume_resp.close()

        self.client.force_login(self.other_candidate)
        self.assertEqual(
            self.client.get(reverse('candidate:application_resume', args=[app.pk])).status_code,
            404,
        )
        self.client.force_login(self.candidate)

        # Notification automatically created on submit
        self.assertTrue(
            CandidateNotification.objects.filter(
                user=self.candidate,
                related_application=app,
            ).exists()
        )

        # Duplicate application prevented
        dup_resp = self.client.post(
            reverse('candidate:job_apply', args=[self.active_job.slug]),
            {'resume_choice': 'existing'},
        )
        self.assertRedirects(dup_resp, reverse('candidate:application_detail', args=[app.pk]))
        self.assertEqual(JobApplication.objects.filter(job=self.active_job, applicant=self.candidate).count(), 1)

    # 10. Save and unsave jobs
    def test_save_and_unsave_jobs(self):
        self.client.force_login(self.candidate)
        save_url = reverse('candidate:toggle_save_job', args=[self.active_job.slug])

        # Save
        resp1 = self.client.post(save_url, {'next': reverse('candidate:saved_jobs')})
        self.assertRedirects(resp1, reverse('candidate:saved_jobs'))
        self.assertTrue(SavedJob.objects.filter(user=self.candidate, job=self.active_job).exists())

        # Saved jobs list displays it
        list_resp = self.client.get(reverse('candidate:saved_jobs'))
        self.assertContains(list_resp, self.active_job.title)

        # Unsave
        resp2 = self.client.post(save_url, {'next': reverse('candidate:saved_jobs')})
        self.assertRedirects(resp2, reverse('candidate:saved_jobs'))
        self.assertFalse(SavedJob.objects.filter(user=self.candidate, job=self.active_job).exists())

    # 11. Application tracking & ownership isolation
    def test_application_tracking_and_ownership(self):
        other_app = JobApplication.objects.create(
            job=self.active_job,
            applicant=self.other_candidate,
            status=JobApplication.Status.SHORTLISTED,
        )
        my_app = JobApplication.objects.create(
            job=self.second_job,
            applicant=self.candidate,
            status=JobApplication.Status.INTERVIEW,
        )

        self.client.force_login(self.candidate)
        list_resp = self.client.get(reverse('candidate:applications'))
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, self.second_job.title)
        self.assertNotContains(list_resp, self.active_job.title)

        # Cannot view another candidate's application or resume
        self.assertEqual(
            self.client.get(reverse('candidate:application_detail', args=[other_app.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('candidate:application_resume', args=[other_app.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse('candidate:application_detail', args=[my_app.pk])).status_code,
            200,
        )

    # 12. Notification ownership, status update signal, and mark read
    def test_notification_ownership_and_mark_read(self):
        app = JobApplication.objects.create(
            job=self.active_job,
            applicant=self.candidate,
        )
        other_app = JobApplication.objects.create(
            job=self.second_job,
            applicant=self.other_candidate,
        )

        # Employer/system updates status -> notification created for applicant
        app.status = JobApplication.Status.INTERVIEW
        app.save()
        self.assertEqual(
            CandidateNotification.objects.filter(user=self.candidate, is_read=False).count(),
            2,
        )

        other_notif = CandidateNotification.objects.filter(user=self.other_candidate).first()
        self.assertIsNotNone(other_notif)

        self.client.force_login(self.candidate)
        notif_page = self.client.get(reverse('candidate:notifications'))
        self.assertEqual(notif_page.status_code, 200)
        self.assertContains(notif_page, self.active_job.title)
        self.assertNotContains(notif_page, self.second_job.title)

        # Candidate cannot mark another candidate's notification read
        self.assertEqual(
            self.client.post(reverse('candidate:notification_read', args=[other_notif.pk])).status_code,
            404,
        )
        other_notif.refresh_from_db()
        self.assertFalse(other_notif.is_read)

        # Mark single notification read
        own_notif = CandidateNotification.objects.filter(user=self.candidate, is_read=False).first()
        self.client.post(reverse('candidate:notification_read', args=[own_notif.pk]))
        own_notif.refresh_from_db()
        self.assertTrue(own_notif.is_read)

        # Mark all remaining read
        self.client.post(reverse('candidate:notifications_read_all'))
        self.assertEqual(
            CandidateNotification.objects.filter(user=self.candidate, is_read=False).count(),
            0,
        )
