from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import CandidateNotification, UserProfile
from companies.models import Company
from jobs.models import Job, JobApplication, JobCategory
from .models import Conversation, DirectMessage

User = get_user_model()


class CommunicationPrivacyAndMessagingTests(TestCase):
    """Verify secure candidate-employer messaging, participant privacy, spam protection, and notifications."""

    def setUp(self):
        self.employer_a = User.objects.create_user(
            username='comm_emp_a',
            email='emp_a@northstar.io',
            password='EmployerPass2026!',
            first_name='Alice',
            last_name='Owner',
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
            username='comm_emp_b',
            email='emp_b@rival.io',
            password='EmployerPass2026!',
        )
        self.company_b = Company.objects.create(
            owner=self.employer_b,
            name='Rival Corp',
            industry='Finance',
            location='Chicago, IL',
        )
        UserProfile.objects.create(
            user=self.employer_b,
            role=UserProfile.Role.EMPLOYER,
            company=self.company_b,
            company_name=self.company_b.name,
        )

        self.candidate_a = User.objects.create_user(
            username='comm_cand_a',
            email='cand_a@example.com',
            password='CandidatePass2026!',
            first_name='Alex',
            last_name='Morgan',
        )
        UserProfile.objects.create(user=self.candidate_a, role=UserProfile.Role.CANDIDATE)

        self.candidate_b = User.objects.create_user(
            username='comm_cand_b',
            email='cand_b@example.com',
            password='CandidatePass2026!',
        )
        UserProfile.objects.create(user=self.candidate_b, role=UserProfile.Role.CANDIDATE)

        self.superuser = User.objects.create_superuser(
            username='comm_admin',
            email='admin@talinkra.com',
            password='AdminPass2026!',
        )

        self.category = JobCategory.objects.get(slug='software-it')
        self.job = Job.objects.create(
            title='Senior Django Engineer',
            company=self.company_a,
            category=self.category,
            location='Remote',
            work_mode=Job.WorkMode.REMOTE,
            description='Build Talinkra messaging.',
            status=Job.Status.PUBLISHED,
        )
        self.application = JobApplication.objects.create(
            job=self.job,
            applicant=self.candidate_a,
            status=JobApplication.Status.REVIEWING,
        )

    def test_participant_only_messaging_privacy_and_notifications(self):
        # Employer A opens conversation from application
        self.client.force_login(self.employer_a)
        start_resp = self.client.get(reverse('employer:application_message', args=[self.application.pk]))
        conv = Conversation.objects.get(application=self.application)
        self.assertRedirects(start_resp, reverse('employer:message_detail', args=[conv.pk]))

        # Employer A sends initial message
        emp_thread_url = reverse('employer:message_detail', args=[conv.pk])
        send_resp = self.client.post(emp_thread_url, {'body': 'Hi Alex, are you available for a call tomorrow?'})
        self.assertRedirects(send_resp, emp_thread_url)
        self.assertEqual(DirectMessage.objects.count(), 1)
        self.assertTrue(
            CandidateNotification.objects.filter(
                user=self.candidate_a,
                notification_type=CandidateNotification.NotificationType.MESSAGE_RECEIVED,
            ).exists()
        )

        # Unrelated candidate B, unrelated employer B, and superuser cannot access private conversation
        cand_thread_url = reverse('candidate:message_detail', args=[conv.pk])
        for intruder, url in (
            (self.candidate_b, cand_thread_url),
            (self.employer_b, emp_thread_url),
            (self.superuser, cand_thread_url),
            (self.superuser, emp_thread_url),
        ):
            self.client.force_login(intruder)
            with self.subTest(intruder=intruder.username, url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url, {'body': 'Snooping attempt'}).status_code, 403)

        # Candidate A views thread (marks employer's message read) and replies
        self.client.force_login(self.candidate_a)
        get_resp = self.client.get(cand_thread_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'are you available for a call tomorrow?')
        first_msg = DirectMessage.objects.first()
        self.assertTrue(first_msg.is_read)
        self.assertIsNotNone(first_msg.read_at)

        reply_resp = self.client.post(cand_thread_url, {'body': 'Yes! Tomorrow at 10 AM works well.'})
        self.assertRedirects(reply_resp, cand_thread_url)
        self.assertEqual(DirectMessage.objects.count(), 2)
        self.assertTrue(
            CandidateNotification.objects.filter(
                user=self.employer_a,
                notification_type=CandidateNotification.NotificationType.MESSAGE_RECEIVED,
            ).exists()
        )

    def test_spam_duplicate_guard_and_withdrawn_application_lock(self):
        self.client.force_login(self.candidate_a)
        self.client.get(reverse('candidate:application_message', args=[self.application.pk]))
        conv = Conversation.objects.get(application=self.application)
        cand_thread_url = reverse('candidate:message_detail', args=[conv.pk])

        # Too short rejected
        short_resp = self.client.post(cand_thread_url, {'body': 'x'})
        self.assertEqual(short_resp.status_code, 200)
        self.assertEqual(DirectMessage.objects.count(), 0)

        # First valid message succeeds
        self.client.post(cand_thread_url, {'body': 'Following up on my portfolio link.'})
        self.assertEqual(DirectMessage.objects.count(), 1)

        # Immediate identical duplicate message is blocked by spam guard
        dup_resp = self.client.post(cand_thread_url, {'body': 'Following up on my portfolio link.'})
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, 'Duplicate message detected')
        self.assertEqual(DirectMessage.objects.count(), 1)

        # Withdrawing application blocks further messages
        self.application.status = JobApplication.Status.WITHDRAWN
        self.application.save()
        withdrawn_resp = self.client.post(cand_thread_url, {'body': 'Another message after withdrawal.'})
        self.assertEqual(withdrawn_resp.status_code, 200)
        self.assertContains(withdrawn_resp, 'withdrawn')
        self.assertEqual(DirectMessage.objects.count(), 1)
