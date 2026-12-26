import shutil
import tempfile
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import (
    CandidateEducation,
    CandidateExperience,
    CandidateNotification,
    CandidateProfile,
    CandidateSkill,
    UserProfile,
)
from companies.models import Company
from .models import ApplicationStatusHistory, Job, JobApplication, JobCategory

User = get_user_model()


def _make_pdf_bytes(tag=b'Talinkra Resume'):
    return b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%' + tag + b'\n%%EOF\n'


class RecruitmentWorkflowTests(TestCase):
    """Comprehensive tests for Milestones 8, 9, and 10 recruitment workflow and security."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.temp_media_dir = tempfile.mkdtemp(prefix='talinkra_wf_media_')
        cls.temp_private_dir = tempfile.mkdtemp(prefix='talinkra_wf_private_')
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
        self.employer_a = User.objects.create_user(
            username='wf_emp_a',
            email='emp_a@northstar.io',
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
            username='wf_emp_b',
            email='emp_b@other.io',
            password='EmployerPass2026!',
            first_name='Bob',
            last_name='Rival',
        )
        self.company_b = Company.objects.create(
            owner=self.employer_b,
            name='RivalCorp',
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
            username='wf_cand',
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
        self.cand_profile, _ = CandidateProfile.objects.get_or_create(user=self.candidate)
        self.cand_profile.headline = 'Senior Python Engineer'
        self.cand_profile.location = 'Austin, TX'
        self.cand_profile.resume.save(
            'profile_v1.pdf',
            SimpleUploadedFile('profile_v1.pdf', _make_pdf_bytes(b'RESUME_V1'), content_type='application/pdf'),
        )
        self.cand_profile.resume_original_name = 'Alex_Resume_v1.pdf'
        self.cand_profile.save()

        CandidateSkill.objects.create(user=self.candidate, name='Django', proficiency='expert')
        CandidateEducation.objects.create(
            user=self.candidate,
            qualification='B.Sc. Computer Science',
            institution='UT Austin',
            field_of_study='Software Engineering',
            start_year=2016,
            end_year=2020,
        )
        CandidateExperience.objects.create(
            user=self.candidate,
            job_title='Backend Developer',
            company_name='CloudBase',
            start_date=date(2021, 1, 1),
            is_current=True,
            responsibilities='Built Django APIs.',
        )

        self.other_candidate = User.objects.create_user(
            username='wf_other_cand',
            email='sam@example.com',
            password='OtherPass2026!',
            first_name='Sam',
            last_name='Rivera',
        )
        UserProfile.objects.create(user=self.other_candidate, role=UserProfile.Role.CANDIDATE)

        self.category = JobCategory.objects.get(slug='software-it')
        self.open_job = Job.objects.create(
            title='Backend Python Developer',
            company=self.company_a,
            category=self.category,
            location='Austin, TX',
            work_mode=Job.WorkMode.REMOTE,
            description='Build Talinkra services.',
            application_deadline=timezone.localdate() + timedelta(days=15),
            status=Job.Status.PUBLISHED,
        )
        self.other_company_job = Job.objects.create(
            title='Rival Data Analyst',
            company=self.company_b,
            category=self.category,
            location='Chicago, IL',
            description='Analyze financial metrics.',
            status=Job.Status.PUBLISHED,
        )
        self.draft_job = Job.objects.create(
            title='Draft Architect',
            company=self.company_a,
            category=self.category,
            location='Austin, TX',
            description='Draft only.',
            status=Job.Status.DRAFT,
        )
        self.expired_job = Job.objects.create(
            title='Expired Engineer',
            company=self.company_a,
            category=self.category,
            location='Austin, TX',
            description='Expired.',
            application_deadline=timezone.localdate() - timedelta(days=1),
            status=Job.Status.PUBLISHED,
        )

    # --- Milestone 8 Tests ---
    def test_apply_route_permissions_and_ineligible_jobs(self):
        apply_url = reverse('jobs:apply', args=[self.open_job.pk])

        # Anonymous redirected to login
        anon_resp = self.client.get(apply_url)
        self.assertEqual(anon_resp.status_code, 302)
        self.assertIn(reverse('accounts:login'), anon_resp['Location'])

        # Employer cannot apply as a candidate
        self.client.force_login(self.employer_a)
        self.assertEqual(self.client.get(apply_url).status_code, 403)
        self.assertEqual(self.client.post(apply_url, {'resume_choice': 'existing'}).status_code, 403)

        # Candidate cannot apply to draft or expired jobs
        self.client.force_login(self.candidate)
        for bad_job in (self.draft_job, self.expired_job):
            resp = self.client.post(
                reverse('jobs:apply', args=[bad_job.pk]),
                {'resume_choice': 'existing'},
            )
            self.assertEqual(resp.status_code, 400)
        self.assertEqual(JobApplication.objects.count(), 0)

    def test_candidate_apply_resume_snapshot_duplicate_prevention_and_invalid_pdf(self):
        self.client.force_login(self.candidate)
        apply_url = reverse('jobs:apply', args=[self.open_job.pk])

        # GET apply page works
        get_resp = self.client.get(apply_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, self.open_job.title)

        # Invalid PDF upload is rejected
        bad_pdf = SimpleUploadedFile('not_a_pdf.pdf', b'<html>evil</html>', content_type='application/pdf')
        bad_resp = self.client.post(
            apply_url,
            {'resume_choice': 'upload', 'resume_file': bad_pdf},
        )
        self.assertEqual(bad_resp.status_code, 400)
        self.assertContains(bad_resp, 'not a valid PDF document', status_code=400)
        self.assertEqual(JobApplication.objects.count(), 0)

        # Valid application using saved resume
        post_resp = self.client.post(
            apply_url,
            {
                'resume_choice': 'existing',
                'cover_letter': 'Strong Django background.',
            },
        )
        app = JobApplication.objects.get(job=self.open_job, applicant=self.candidate)
        self.assertRedirects(post_resp, reverse('candidate:application_detail', args=[app.pk]))
        self.assertEqual(app.status, JobApplication.Status.APPLIED)
        self.assertEqual(app.resume_original_name, 'Alex_Resume_v1.pdf')

        # Initial status history and notifications created for candidate & employer
        self.assertEqual(ApplicationStatusHistory.objects.filter(application=app).count(), 1)
        self.assertEqual(
            CandidateNotification.objects.filter(
                user=self.candidate,
                notification_type=CandidateNotification.NotificationType.APPLICATION_SUBMITTED,
            ).count(),
            1,
        )
        self.assertEqual(
            CandidateNotification.objects.filter(
                user=self.employer_a,
                notification_type=CandidateNotification.NotificationType.APPLICATION_RECEIVED,
            ).count(),
            1,
        )

        # Replace candidate profile resume later -> submitted application snapshot remains RESUME_V1
        self.client.post(
            reverse('candidate:resume'),
            {
                'resume': SimpleUploadedFile(
                    'profile_v2.pdf',
                    _make_pdf_bytes(b'RESUME_V2'),
                    content_type='application/pdf',
                )
            },
        )
        app.refresh_from_db()
        with app.resume.open('rb') as app_file:
            app_bytes = app_file.read()
        self.assertIn(b'RESUME_V1', app_bytes)
        self.assertNotIn(b'RESUME_V2', app_bytes)

        # Duplicate application is prevented and does not duplicate notifications/history
        dup_resp = self.client.post(apply_url, {'resume_choice': 'existing'})
        self.assertRedirects(dup_resp, reverse('candidate:application_detail', args=[app.pk]))
        self.assertEqual(JobApplication.objects.filter(job=self.open_job, applicant=self.candidate).count(), 1)
        self.assertEqual(ApplicationStatusHistory.objects.filter(application=app).count(), 1)
        self.assertEqual(
            CandidateNotification.objects.filter(
                user=self.employer_a,
                notification_type=CandidateNotification.NotificationType.APPLICATION_RECEIVED,
            ).count(),
            1,
        )

    # --- Milestone 9 & Resume Security Tests ---
    def test_employer_application_management_transitions_history_and_isolation(self):
        app_a = JobApplication(
            job=self.open_job,
            applicant=self.candidate,
            cover_letter='I love building Django platforms.',
            status=JobApplication.Status.APPLIED,
        )
        app_a.resume.save(
            'app_a.pdf',
            SimpleUploadedFile('app_a.pdf', _make_pdf_bytes(b'APP_A_PDF'), content_type='application/pdf'),
            save=False,
        )
        app_a.resume_original_name = 'Alex_App.pdf'
        app_a.save()

        app_b = JobApplication.objects.create(
            job=self.other_company_job,
            applicant=self.other_candidate,
            status=JobApplication.Status.APPLIED,
        )

        # Candidate cannot access employer application views
        self.client.force_login(self.candidate)
        self.assertEqual(self.client.get(reverse('employer:applications')).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('employer:application_status', args=[app_a.pk]),
                {'status': JobApplication.Status.SHORTLISTED},
            ).status_code,
            403,
        )

        # Employer A sees only Company A applications and applicant profile details
        self.client.force_login(self.employer_a)
        list_resp = self.client.get(reverse('employer:applications'), {'q': 'Alex'})
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, 'Alex Morgan')
        self.assertNotContains(list_resp, 'Sam Rivera')
        self.assertNotContains(list_resp, 'Rival Data Analyst')

        detail_resp = self.client.get(reverse('employer:application_detail', args=[app_a.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, 'Senior Python Engineer')
        self.assertContains(detail_resp, 'Django')
        self.assertContains(detail_resp, 'UT Austin')
        self.assertContains(detail_resp, 'CloudBase')
        self.assertContains(detail_resp, 'I love building Django platforms.')

        # Authorized employer can download application resume; unauthorized employer gets 404
        res_resp = self.client.get(reverse('employer:application_resume', args=[app_a.pk]))
        self.assertEqual(res_resp.status_code, 200)
        self.assertEqual(res_resp['Content-Type'], 'application/pdf')
        res_resp.close()

        self.client.force_login(self.employer_b)
        self.assertEqual(self.client.get(reverse('employer:application_detail', args=[app_a.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('employer:application_resume', args=[app_a.pk])).status_code, 404)
        self.assertEqual(
            self.client.post(
                reverse('employer:application_status', args=[app_a.pk]),
                {'status': JobApplication.Status.REJECTED},
            ).status_code,
            404,
        )

        # Employer A transitions: Applied -> Under Review -> Shortlisted -> Accepted
        self.client.force_login(self.employer_a)
        status_url = reverse('employer:application_status', args=[app_a.pk])

        self.client.post(status_url, {'status': JobApplication.Status.REVIEWING, 'note': 'Initial screen'})
        self.client.post(status_url, {'status': JobApplication.Status.SHORTLISTED, 'note': 'Strong skills'})
        self.client.post(status_url, {'status': JobApplication.Status.ACCEPTED, 'note': 'Offer extended'})

        app_a.refresh_from_db()
        self.assertEqual(app_a.status, JobApplication.Status.ACCEPTED)
        self.assertEqual(ApplicationStatusHistory.objects.filter(application=app_a).count(), 4)

        # Invalid transition from final ACCEPTED status -> REJECTED is rejected (400)
        invalid_resp = self.client.post(status_url, {'status': JobApplication.Status.REJECTED})
        self.assertEqual(invalid_resp.status_code, 400)
        app_a.refresh_from_db()
        self.assertEqual(app_a.status, JobApplication.Status.ACCEPTED)
        self.assertEqual(ApplicationStatusHistory.objects.filter(application=app_a).count(), 4)

        # Candidate received notifications for submission + 3 status updates = 4
        self.assertEqual(CandidateNotification.objects.filter(user=self.candidate).count(), 4)

        # Employer dashboard reflects real DB statistics
        dash_resp = self.client.get(reverse('employer:dashboard'))
        self.assertEqual(dash_resp.context['total_applications_count'], 1)
        self.assertEqual(dash_resp.context['accepted_count'], 1)
        self.assertEqual(dash_resp.context['rejected_count'], 0)

        # Verify reject workflow on a second application
        app_a2 = JobApplication.objects.create(
            job=self.open_job,
            applicant=self.other_candidate,
            status=JobApplication.Status.APPLIED,
        )
        self.client.post(
            reverse('employer:application_status', args=[app_a2.pk]),
            {'status': JobApplication.Status.REJECTED, 'note': 'Position filled'},
        )
        app_a2.refresh_from_db()
        self.assertEqual(app_a2.status, JobApplication.Status.REJECTED)
        # Employer B's app_b remained untouched
        app_b.refresh_from_db()
        self.assertEqual(app_b.status, JobApplication.Status.APPLIED)

    # --- Milestone 10 Tests ---
    def test_candidate_tracking_withdrawal_history_and_notifications(self):
        app = JobApplication.objects.create(
            job=self.open_job,
            applicant=self.candidate,
            status=JobApplication.Status.REVIEWING,
        )
        other_app = JobApplication.objects.create(
            job=self.other_company_job,
            applicant=self.other_candidate,
            status=JobApplication.Status.APPLIED,
        )

        self.client.force_login(self.candidate)

        # Search and filter own applications only
        list_resp = self.client.get(reverse('candidate:applications'), {'q': 'Northstar'})
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, self.open_job.title)
        self.assertNotContains(list_resp, self.other_company_job.title)

        # Cannot access or withdraw another candidate's application
        self.assertEqual(self.client.get(reverse('candidate:application_detail', args=[other_app.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('candidate:application_withdraw', args=[other_app.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('candidate:application_withdraw', args=[other_app.pk])).status_code, 404)

        # Withdraw confirmation GET + POST
        withdraw_url = reverse('candidate:application_withdraw', args=[app.pk])
        w_get = self.client.get(withdraw_url)
        self.assertEqual(w_get.status_code, 200)
        self.assertContains(w_get, 'Withdraw your application?')

        w_post = self.client.post(withdraw_url, {'note': 'Accepted another offer'})
        self.assertRedirects(w_post, reverse('candidate:application_detail', args=[app.pk]))
        app.refresh_from_db()
        self.assertEqual(app.status, JobApplication.Status.WITHDRAWN)
        self.assertIsNotNone(app.withdrawn_at)

        # History & employer withdrawal notification created
        self.assertTrue(
            ApplicationStatusHistory.objects.filter(
                application=app,
                previous_status=JobApplication.Status.REVIEWING,
                new_status=JobApplication.Status.WITHDRAWN,
                note='Accepted another offer',
            ).exists()
        )
        self.assertTrue(
            CandidateNotification.objects.filter(
                user=self.employer_a,
                notification_type=CandidateNotification.NotificationType.APPLICATION_WITHDRAWN,
                related_application=app,
            ).exists()
        )

        # Cannot withdraw again once already withdrawn
        w_repeat = self.client.post(withdraw_url)
        self.assertEqual(w_repeat.status_code, 400)

        # Employer cannot alter a withdrawn application
        self.client.force_login(self.employer_a)
        emp_change_withdrawn = self.client.post(
            reverse('employer:application_status', args=[app.pk]),
            {'status': JobApplication.Status.SHORTLISTED},
        )
        self.assertEqual(emp_change_withdrawn.status_code, 400)
        app.refresh_from_db()
        self.assertEqual(app.status, JobApplication.Status.WITHDRAWN)

        # Employer can view and mark-read their notifications
        notif_page = self.client.get(reverse('employer:notifications'))
        self.assertEqual(notif_page.status_code, 200)
        self.assertContains(notif_page, 'Application Withdrawn')
        self.client.post(reverse('employer:notifications_read_all'))
        self.assertEqual(CandidateNotification.objects.filter(user=self.employer_a, is_read=False).count(), 0)
