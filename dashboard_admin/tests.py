from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CandidateNotification, UserProfile
from companies.models import Company, CompanyVerificationHistory
from jobs.models import Job, JobApplication, JobCategory, JobReport
from .models import AdminAuditLog, PlatformSettings

User = get_user_model()


class AdminDashboardAndModerationTests(TestCase):
    """Comprehensive tests for Admin permissions, user/company/job moderation, reporting, analytics, and audit logs."""

    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username='talinkra_super',
            email='super@talinkra.com',
            password='SuperPass2026!',
        )
        self.ordinary_staff = User.objects.create_user(
            username='plain_staff',
            email='plain_staff@talinkra.com',
            password='StaffPass2026!',
            is_staff=True,
        )
        self.authorized_staff = User.objects.create_user(
            username='mod_staff',
            email='mod_staff@talinkra.com',
            password='StaffPass2026!',
            is_staff=True,
        )
        perm = Permission.objects.get(
            codename='access_admin_dashboard',
            content_type__app_label='dashboard_admin',
        )
        self.authorized_staff.user_permissions.add(perm)

        self.employer = User.objects.create_user(
            username='emp_owner',
            email='emp@northstar.io',
            password='EmployerPass2026!',
            first_name='Alice',
            last_name='Owner',
        )
        self.company = Company.objects.create(
            owner=self.employer,
            name='Verified Trust Corp',  # Must NOT auto-verify by name
            industry='Software Engineering',
            location='Austin, TX',
        )
        UserProfile.objects.create(
            user=self.employer,
            role=UserProfile.Role.EMPLOYER,
            company=self.company,
            company_name=self.company.name,
        )

        self.candidate = User.objects.create_user(
            username='cand_alice',
            email='alice.cand@example.com',
            password='CandidatePass2026!',
            first_name='Alice',
            last_name='Candidate',
        )
        UserProfile.objects.create(user=self.candidate, role=UserProfile.Role.CANDIDATE)

        self.category = JobCategory.objects.get(slug='software-it')
        self.job = Job.objects.create(
            title='Platform Backend Engineer',
            company=self.company,
            category=self.category,
            location='Austin, TX',
            work_mode=Job.WorkMode.REMOTE,
            description='Build reliable recruitment workflows.',
            status=Job.Status.PUBLISHED,
        )

    def test_admin_dashboard_strict_permissions(self):
        admin_urls = [
            reverse('admin_dashboard:overview'),
            reverse('admin_dashboard:users'),
            reverse('admin_dashboard:companies'),
            reverse('admin_dashboard:employer_verification'),
            reverse('admin_dashboard:jobs'),
            reverse('admin_dashboard:job_approvals'),
            reverse('admin_dashboard:reports'),
            reverse('admin_dashboard:analytics'),
            reverse('admin_dashboard:notifications'),
            reverse('admin_dashboard:settings'),
        ]

        # Anonymous -> 302 login
        for url in admin_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302)
            self.assertIn(reverse('accounts:login'), resp['Location'])

        # Candidate, Employer, and ordinary is_staff=True -> 403 Forbidden
        for denied_user in (self.candidate, self.employer, self.ordinary_staff):
            self.client.force_login(denied_user)
            for url in admin_urls:
                with self.subTest(user=denied_user.username, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)

        # Staff with explicit access_admin_dashboard permission -> 200 OK
        self.client.force_login(self.authorized_staff)
        for url in admin_urls:
            with self.subTest(user='authorized_staff', url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

        # Superuser -> 200 OK
        self.client.force_login(self.superuser)
        resp_overview = self.client.get(reverse('admin_dashboard:overview'))
        self.assertEqual(resp_overview.status_code, 200)
        self.assertEqual(resp_overview.context['stats']['total_users'], User.objects.count())
        self.assertEqual(resp_overview.context['stats']['total_companies'], 1)
        self.assertEqual(resp_overview.context['stats']['verified_companies'], 0)

    def test_user_management_safeguards_and_audit_logging(self):
        self.client.force_login(self.superuser)

        # Never expose password hash in user detail
        detail_resp = self.client.get(reverse('admin_dashboard:user_detail', args=[self.candidate.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertNotContains(detail_resp, self.candidate.password)

        # Edit permitted info
        edit_resp = self.client.post(
            reverse('admin_dashboard:user_detail', args=[self.candidate.pk]),
            {
                'first_name': 'Alicia',
                'last_name': 'Morgan',
                'email': 'alicia.morgan@example.com',
                'phone_number': '+1 555 900 1234',
            },
        )
        self.assertRedirects(edit_resp, reverse('admin_dashboard:user_detail', args=[self.candidate.pk]))
        self.candidate.refresh_from_db()
        self.assertEqual(self.candidate.first_name, 'Alicia')
        self.assertEqual(self.candidate.profile.phone_number, '+1 555 900 1234')

        # Cannot deactivate self
        self.client.post(reverse('admin_dashboard:user_toggle_active', args=[self.superuser.pk]))
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_active)

        # Cannot deactivate last active superuser even by another authorized admin
        self.client.force_login(self.authorized_staff)
        self.client.post(reverse('admin_dashboard:user_toggle_active', args=[self.superuser.pk]))
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_active)

        # Can deactivate and reactivate a normal candidate with audit logging
        self.client.post(reverse('admin_dashboard:user_toggle_active', args=[self.candidate.pk]))
        self.candidate.refresh_from_db()
        self.assertFalse(self.candidate.is_active)
        self.assertTrue(
            AdminAuditLog.objects.filter(
                action_type=AdminAuditLog.ActionType.USER_DEACTIVATED,
                target_id=str(self.candidate.pk),
            ).exists()
        )

    def test_company_verification_workflow_history_and_notifications(self):
        # Company name containing "Verified" must still start Pending and unverified
        self.assertEqual(self.company.verification_status, Company.VerificationStatus.PENDING)
        self.assertFalse(self.company.is_verified)

        self.client.force_login(self.superuser)
        action_url = reverse('admin_dashboard:employer_verification_action', args=[self.company.pk])

        # Reject without reason fails gracefully and keeps status unchanged
        self.client.post(
            action_url,
            {
                'verification_status': Company.VerificationStatus.REJECTED,
                'rejection_reason': '',
            },
        )
        self.company.refresh_from_db()
        self.assertEqual(self.company.verification_status, Company.VerificationStatus.PENDING)

        # Request corrections
        self.client.post(
            action_url,
            {
                'verification_status': Company.VerificationStatus.REQUIRES_CORRECTION,
                'verification_notes': 'Please add your business registration number.',
            },
        )
        self.company.refresh_from_db()
        self.assertEqual(self.company.verification_status, Company.VerificationStatus.REQUIRES_CORRECTION)
        self.assertFalse(self.company.is_verified)

        # Verify company
        self.client.post(
            action_url,
            {
                'verification_status': Company.VerificationStatus.VERIFIED,
                'verification_notes': 'Verified business domain and registration.',
            },
        )
        self.company.refresh_from_db()
        self.assertEqual(self.company.verification_status, Company.VerificationStatus.VERIFIED)
        self.assertTrue(self.company.is_verified)
        self.assertEqual(self.company.reviewed_by, self.superuser)
        self.assertIsNotNone(self.company.reviewed_at)
        self.assertEqual(CompanyVerificationHistory.objects.filter(company=self.company).count(), 2)
        self.assertTrue(
            CandidateNotification.objects.filter(
                user=self.employer,
                notification_type=CandidateNotification.NotificationType.EMPLOYER_VERIFICATION,
            ).exists()
        )

    def test_job_moderation_visibility_approval_resubmission_and_delete_audit(self):
        # Enable require_job_approval setting via Admin Settings
        self.client.force_login(self.superuser)
        self.client.post(
            reverse('admin_dashboard:settings'),
            {
                'require_job_approval': 'on',
                'allow_job_reporting': 'on',
                'allow_candidate_employer_messaging': 'on',
            },
        )
        self.assertTrue(PlatformSettings.get_solo().require_job_approval)

        # Employer creates a published job -> enters PENDING moderation and stays hidden publicly
        self.client.force_login(self.employer)
        create_resp = self.client.post(
            reverse('employer:job_create'),
            {
                'title': 'Security Architect',
                'category': self.category.pk,
                'location': 'Remote',
                'work_mode': Job.WorkMode.REMOTE,
                'employment_type': Job.EmploymentType.FULL_TIME,
                'experience_level': Job.ExperienceLevel.LEAD,
                'salary_currency': 'USD',
                'status': Job.Status.PUBLISHED,
                'description': 'Architect cloud security controls.',
            },
        )
        self.assertRedirects(create_resp, reverse('employer:jobs'))
        sec_job = Job.objects.get(title='Security Architect')
        self.assertEqual(sec_job.moderation_status, Job.ModerationStatus.PENDING)
        self.assertFalse(sec_job.is_open_for_applications)
        self.assertEqual(self.client.get(reverse('jobs:detail_by_id', args=[sec_job.pk])).status_code, 404)

        # Admin requests correction -> still hidden
        self.client.force_login(self.superuser)
        self.client.post(
            reverse('admin_dashboard:job_moderate', args=[sec_job.pk]),
            {'action': 'request_correction', 'moderation_notes': 'Specify required certifications.'},
        )
        sec_job.refresh_from_db()
        self.assertEqual(sec_job.moderation_status, Job.ModerationStatus.REQUIRES_CORRECTION)
        self.assertEqual(self.client.get(reverse('jobs:detail_by_id', args=[sec_job.pk])).status_code, 404)

        # Employer edits job -> resubmits to PENDING
        self.client.force_login(self.employer)
        edit_resp = self.client.post(
            reverse('employer:job_edit', args=[sec_job.pk]),
            {
                'title': 'Security Architect (CISSP)',
                'category': self.category.pk,
                'location': 'Remote',
                'work_mode': Job.WorkMode.REMOTE,
                'employment_type': Job.EmploymentType.FULL_TIME,
                'experience_level': Job.ExperienceLevel.LEAD,
                'salary_currency': 'USD',
                'status': Job.Status.PUBLISHED,
                'description': 'Architect cloud security controls with CISSP.',
            },
        )
        self.assertRedirects(edit_resp, reverse('employer:jobs'))
        sec_job.refresh_from_db()
        self.assertEqual(sec_job.moderation_status, Job.ModerationStatus.PENDING)

        # Admin approves -> now publicly visible!
        self.client.force_login(self.superuser)
        self.client.post(
            reverse('admin_dashboard:job_moderate', args=[sec_job.pk]),
            {'action': 'approve', 'moderation_notes': 'Looks great.'},
        )
        sec_job.refresh_from_db()
        self.assertEqual(sec_job.moderation_status, Job.ModerationStatus.APPROVED)
        self.assertEqual(self.client.get(reverse('jobs:detail_by_id', args=[sec_job.pk])).status_code, 200)

        # Admin deletes job with confirmation -> audit log created
        self.client.post(reverse('admin_dashboard:job_delete', args=[sec_job.pk]))
        self.assertFalse(Job.objects.filter(pk=sec_job.pk).exists())
        self.assertTrue(
            AdminAuditLog.objects.filter(
                action_type=AdminAuditLog.ActionType.JOB_DELETED,
                target_id=str(sec_job.pk),
            ).exists()
        )

    def test_job_reporting_duplicate_prevention_and_resolution(self):
        report_url = reverse('jobs:report', args=[self.job.pk])

        # Owner cannot report own job
        self.client.force_login(self.employer)
        self.client.post(
            report_url,
            {'reason': JobReport.Reason.SPAM, 'details': 'Testing self report rejection.'},
        )
        self.assertEqual(JobReport.objects.count(), 0)

        # Candidate submits valid report
        self.client.force_login(self.candidate)
        self.client.post(
            report_url,
            {
                'reason': JobReport.Reason.MISLEADING_INFO,
                'details': 'Salary range and remote status conflict in listing text.',
            },
        )
        self.assertEqual(JobReport.objects.count(), 1)

        # Duplicate report from same user prevented
        self.client.post(
            report_url,
            {
                'reason': JobReport.Reason.SPAM,
                'details': 'Submitting duplicate report attempt.',
            },
        )
        self.assertEqual(JobReport.objects.count(), 1)

        # Admin resolves report and deactivates job
        report = JobReport.objects.first()
        self.client.force_login(self.superuser)
        self.client.post(
            reverse('admin_dashboard:report_detail', args=[report.pk]),
            {
                'status': JobReport.Status.RESOLVED,
                'resolution_note': 'Confirmed misleading details; deactivated posting.',
                'assign_to_me': 'on',
                'deactivate_job': 'on',
            },
        )
        report.refresh_from_db()
        self.job.refresh_from_db()
        self.assertEqual(report.status, JobReport.Status.RESOLVED)
        self.assertEqual(report.reviewed_by, self.superuser)
        self.assertIsNotNone(report.reviewed_at)
        self.assertEqual(self.job.status, Job.Status.INACTIVE)
        self.assertFalse(self.job.is_active)
        self.assertTrue(
            CandidateNotification.objects.filter(
                user=self.candidate,
                notification_type=CandidateNotification.NotificationType.JOB_REPORT,
            ).exists()
        )

    def test_analytics_filters_and_real_data_api(self):
        JobApplication.objects.create(
            job=self.job,
            applicant=self.candidate,
            status=JobApplication.Status.SHORTLISTED,
        )
        self.client.force_login(self.superuser)

        for rng in ('7d', '30d', '90d', '12m'):
            resp = self.client.get(reverse('admin_dashboard:analytics_data'), {'range': rng})
            self.assertEqual(resp.status_code, 200)
            payload = resp.json()
            self.assertEqual(payload['range_key'], rng)
            self.assertEqual(payload['charts']['role_distribution']['values'], [1, 1])
            self.assertEqual(payload['summary_kpis']['apps_in_range'], 1)

        today = timezone.localdate()
        custom_resp = self.client.get(
            reverse('admin_dashboard:analytics_data'),
            {
                'range': 'custom',
                'start_date': (today - timedelta(days=5)).isoformat(),
                'end_date': today.isoformat(),
            },
        )
        self.assertEqual(custom_resp.status_code, 200)
        self.assertEqual(custom_resp.json()['range_key'], 'custom')

    def test_admin_announcement_broadcast(self):
        self.client.force_login(self.superuser)
        resp = self.client.post(
            reverse('admin_dashboard:notifications'),
            {
                'audience': 'candidates',
                'title': 'Scheduled Maintenance',
                'message': 'Platform updates scheduled tonight.',
                'action_url': '/jobs/',
            },
        )
        self.assertRedirects(resp, reverse('admin_dashboard:notifications'))
        self.assertTrue(
            CandidateNotification.objects.filter(
                user=self.candidate,
                notification_type=CandidateNotification.NotificationType.ANNOUNCEMENT,
            ).exists()
        )
        self.assertFalse(
            CandidateNotification.objects.filter(
                user=self.employer,
                notification_type=CandidateNotification.NotificationType.ANNOUNCEMENT,
            ).exists()
        )
