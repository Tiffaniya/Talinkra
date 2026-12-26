from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from accounts.models import CandidateNotification
from .models import ApplicationStatusHistory, JobApplication


@receiver(pre_save, sender=JobApplication)
def track_previous_application_status(sender, instance, **kwargs):
    """Store prior application status so post_save can detect real status transitions."""
    if instance.pk:
        instance._previous_status = (
            JobApplication.objects.filter(pk=instance.pk)
            .values_list('status', flat=True)
            .first()
        )
    else:
        instance._previous_status = None


@receiver(post_save, sender=JobApplication)
def handle_application_history_and_notifications(sender, instance, created, **kwargs):
    """Record auditable status history and create database notifications on real transitions."""
    applicant_name = instance.applicant.get_full_name().strip() or instance.applicant.username
    company_owner = instance.job.company.owner

    if created:
        if not getattr(instance, '_skip_signal_history', False):
            ApplicationStatusHistory.objects.create(
                application=instance,
                previous_status='',
                new_status=instance.status,
                changed_by=getattr(instance, '_status_actor', None) or instance.applicant,
                note=getattr(instance, '_status_note', ''),
            )

        CandidateNotification.objects.create(
            user=instance.applicant,
            title=f'Application Submitted: {instance.job.title}',
            message=(
                f'Your application for {instance.job.title} at {instance.job.company.name} '
                f'has been received with status "{instance.get_status_display()}".'
            ),
            notification_type=CandidateNotification.NotificationType.APPLICATION_SUBMITTED,
            related_job=instance.job,
            related_application=instance,
        )

        if company_owner is not None and company_owner.pk != instance.applicant_id:
            CandidateNotification.objects.create(
                user=company_owner,
                title=f'New Application Received: {instance.job.title}',
                message=(
                    f'{applicant_name} applied for {instance.job.title} at {instance.job.company.name}.'
                ),
                notification_type=CandidateNotification.NotificationType.APPLICATION_RECEIVED,
                related_job=instance.job,
                related_application=instance,
            )
        return

    previous_status = getattr(instance, '_previous_status', None)
    if previous_status and previous_status != instance.status:
        if not getattr(instance, '_skip_signal_history', False):
            ApplicationStatusHistory.objects.create(
                application=instance,
                previous_status=previous_status,
                new_status=instance.status,
                changed_by=getattr(instance, '_status_actor', None),
                note=getattr(instance, '_status_note', ''),
            )

        if instance.status == JobApplication.Status.WITHDRAWN:
            if company_owner is not None and company_owner.pk != instance.applicant_id:
                CandidateNotification.objects.create(
                    user=company_owner,
                    title=f'Application Withdrawn: {instance.job.title}',
                    message=(
                        f'{applicant_name} withdrew their application for {instance.job.title}.'
                    ),
                    notification_type=CandidateNotification.NotificationType.APPLICATION_WITHDRAWN,
                    related_job=instance.job,
                    related_application=instance,
                )
        else:
            CandidateNotification.objects.create(
                user=instance.applicant,
                title=f'Application Update: {instance.job.title}',
                message=(
                    f'Your application for {instance.job.title} at {instance.job.company.name} '
                    f'is now "{instance.get_status_display()}".'
                ),
                notification_type=CandidateNotification.NotificationType.STATUS_UPDATED,
                related_job=instance.job,
                related_application=instance,
            )
