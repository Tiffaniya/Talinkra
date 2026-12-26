from django.conf import settings
from django.db import models


class PlatformSettings(models.Model):
    """Singleton platform governance & moderation settings managed from the Admin Dashboard."""

    require_job_approval = models.BooleanField(
        default=False,
        help_text='Require administrator approval before newly published employer jobs appear publicly.',
    )
    require_verified_company_to_publish = models.BooleanField(
        default=False,
        help_text='Require companies to be verified before their jobs publish without admin review.',
    )
    allow_job_reporting = models.BooleanField(
        default=True,
        help_text='Allow authenticated users to report suspicious or inappropriate job postings.',
    )
    allow_candidate_employer_messaging = models.BooleanField(
        default=True,
        help_text='Allow direct messaging between candidates and employers on active applications.',
    )
    maintenance_notice = models.CharField(
        max_length=255,
        blank=True,
        help_text='Optional platform notice banner shown across dashboards.',
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='updated_platform_settings',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Platform Settings'
        verbose_name_plural = 'Platform Settings'
        permissions = [
            ('access_admin_dashboard', 'Can access Talinkra Admin Dashboard'),
        ]

    def __str__(self):
        return 'Talinkra Platform Settings'

    @classmethod
    def get_solo(cls):
        """Return the singleton settings record, creating defaults if absent."""
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class AdminAuditLog(models.Model):
    """Immutable audit log of sensitive administrative actions."""

    class ActionType(models.TextChoices):
        USER_ACTIVATED = 'user_activated', 'User Activated'
        USER_DEACTIVATED = 'user_deactivated', 'User Deactivated'
        USER_EDITED = 'user_edited', 'User Edited'
        COMPANY_UNDER_REVIEW = 'company_under_review', 'Company Marked Under Review'
        COMPANY_VERIFIED = 'company_verified', 'Company Verified'
        COMPANY_REJECTED = 'company_rejected', 'Company Rejected'
        COMPANY_CORRECTION = 'company_correction', 'Company Correction Requested'
        JOB_APPROVED = 'job_approved', 'Job Approved'
        JOB_REJECTED = 'job_rejected', 'Job Rejected'
        JOB_CORRECTION = 'job_correction', 'Job Correction Requested'
        JOB_DEACTIVATED = 'job_deactivated', 'Job Deactivated'
        JOB_CLOSED = 'job_closed', 'Job Closed'
        JOB_DELETED = 'job_deleted', 'Job Deleted'
        REPORT_ASSIGNED = 'report_assigned', 'Report Assigned / Reviewed'
        REPORT_RESOLVED = 'report_resolved', 'Report Resolved'
        REPORT_DISMISSED = 'report_dismissed', 'Report Dismissed'
        ANNOUNCEMENT_SENT = 'announcement_sent', 'Announcement Sent'
        SETTINGS_UPDATED = 'settings_updated', 'Platform Settings Updated'

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='admin_audit_logs',
    )
    action_type = models.CharField(
        max_length=40,
        choices=ActionType.choices,
        db_index=True,
    )
    target_model = models.CharField(max_length=80)
    target_id = models.CharField(max_length=64, blank=True)
    target_repr = models.CharField(max_length=200)
    details = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['action_type', '-created_at'], name='audit_action_created_idx'),
        ]

    def __str__(self):
        actor_label = self.actor.username if self.actor else 'system'
        return f'[{self.created_at:%Y-%m-%d %H:%M}] {actor_label}: {self.get_action_type_display()} -> {self.target_repr}'
