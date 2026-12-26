from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from accounts.models import CandidateNotification
from dashboard_admin.models import PlatformSettings
from jobs.models import JobApplication
from .models import Conversation, DirectMessage

User = get_user_model()


def create_notification(
    *,
    user,
    title,
    message,
    notification_type=CandidateNotification.NotificationType.SYSTEM,
    category=None,
    related_job=None,
    related_application=None,
    related_company=None,
    action_url='',
):
    """Create a database-backed notification without duplicating notification models."""
    if user is None:
        return None
    resolved_category = category or CandidateNotification._TYPE_CATEGORY_MAP.get(
        notification_type,
        CandidateNotification.Category.SYSTEM,
    )
    return CandidateNotification.objects.create(
        user=user,
        title=title[:160],
        message=message,
        category=resolved_category,
        notification_type=notification_type,
        related_job=related_job,
        related_application=related_application,
        related_company=related_company,
        action_url=(action_url or '')[:255],
    )


def notify_admins(
    *,
    title,
    message,
    notification_type=CandidateNotification.NotificationType.SYSTEM,
    category=None,
    related_job=None,
    related_application=None,
    related_company=None,
    action_url='',
):
    """Send an in-app notification to authorized Talinkra administrators."""
    admin_users = (
        User.objects.filter(is_active=True)
        .filter(
            Q(is_superuser=True)
            | Q(
                is_staff=True,
                user_permissions__codename='access_admin_dashboard',
                user_permissions__content_type__app_label='dashboard_admin',
            )
            | Q(
                is_staff=True,
                groups__permissions__codename='access_admin_dashboard',
                groups__permissions__content_type__app_label='dashboard_admin',
            )
        )
        .distinct()
    )
    created = []
    for admin_user in admin_users:
        created.append(
            create_notification(
                user=admin_user,
                title=title,
                message=message,
                notification_type=notification_type,
                category=category,
                related_job=related_job,
                related_application=related_application,
                related_company=related_company,
                action_url=action_url,
            )
        )
    return created


def get_or_create_conversation_for_application(application):
    """Return or create the private conversation for a legitimate JobApplication."""
    owner = application.job.company.owner
    if owner is None:
        raise ValidationError('This company does not currently have an active employer owner to message.')
    if owner.pk == application.applicant_id:
        raise ValidationError('You cannot open a conversation with yourself.')

    conversation, created = Conversation.objects.get_or_create(
        application=application,
        defaults={
            'job': application.job,
            'candidate': application.applicant,
            'employer': owner,
        },
    )
    if not created and conversation.employer_id != owner.pk:
        conversation.employer = owner
        conversation.save(update_fields=['employer'])
    return conversation


def send_direct_message(*, conversation, sender, body):
    """Validate, spam-check, persist, and notify on a candidate-employer message."""
    settings_obj = PlatformSettings.get_solo()
    if not settings_obj.allow_candidate_employer_messaging:
        raise ValidationError('Direct messaging is currently disabled by platform administrators.')

    if not conversation.is_participant(sender):
        raise ValidationError('You are not authorized to send messages in this conversation.')

    if conversation.application.status == JobApplication.Status.WITHDRAWN:
        raise ValidationError('This application was withdrawn and can no longer receive new messages.')

    cleaned_body = (body or '').strip()
    if len(cleaned_body) < 2:
        raise ValidationError('Please enter a message of at least 2 characters.')
    if len(cleaned_body) > 2000:
        raise ValidationError('Message cannot exceed 2000 characters.')

    now = timezone.now()

    # Spam & duplicate rapid-submission guard
    duplicate_exists = DirectMessage.objects.filter(
        conversation=conversation,
        sender=sender,
        body=cleaned_body,
        created_at__gte=now - timedelta(seconds=30),
    ).exists()
    if duplicate_exists:
        raise ValidationError('Duplicate message detected. Please avoid sending the same message repeatedly.')

    recent_count = DirectMessage.objects.filter(
        sender=sender,
        created_at__gte=now - timedelta(minutes=1),
    ).count()
    if recent_count >= 10:
        raise ValidationError('You are sending messages too quickly. Please wait a minute before sending again.')

    receiver = (
        conversation.employer
        if sender.pk == conversation.candidate_id
        else conversation.candidate
    )

    with transaction.atomic():
        msg = DirectMessage.objects.create(
            conversation=conversation,
            sender=sender,
            receiver=receiver,
            body=cleaned_body,
        )
        conversation.last_message_at = msg.created_at
        conversation.save(update_fields=['last_message_at'])

    sender_name = sender.get_full_name().strip() or sender.username
    receiver_url = (
        reverse('employer:message_detail', args=[conversation.pk])
        if receiver.pk == conversation.employer_id
        else reverse('candidate:message_detail', args=[conversation.pk])
    )
    create_notification(
        user=receiver,
        title=f'New Message: {conversation.job.title}',
        message=f'{sender_name} sent you a message regarding "{conversation.job.title}".',
        notification_type=CandidateNotification.NotificationType.MESSAGE_RECEIVED,
        category=CandidateNotification.Category.COMMUNICATION,
        related_job=conversation.job,
        related_application=conversation.application,
        action_url=receiver_url,
    )
    return msg
