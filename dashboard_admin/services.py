from datetime import date, datetime, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import TruncDate, TruncMonth
from django.urls import reverse
from django.utils import timezone

from accounts.models import CandidateNotification, UserProfile
from communications.services import create_notification
from companies.models import Company, CompanyVerificationHistory
from jobs.models import Job, JobApplication, JobCategory, JobReport
from .models import AdminAuditLog, PlatformSettings

User = get_user_model()


def get_client_ip(request):
    if not request:
        return None
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def log_admin_action(
    *,
    actor,
    action_type,
    target_model,
    target_id='',
    target_repr,
    details='',
    request=None,
):
    """Create an immutable audit log record for an administrative action."""
    return AdminAuditLog.objects.create(
        actor=actor,
        action_type=action_type,
        target_model=target_model[:80],
        target_id=str(target_id or '')[:64],
        target_repr=str(target_repr)[:200],
        details=(details or '').strip(),
        ip_address=get_client_ip(request),
    )


def verify_company(*, company, actor, new_status, notes='', reason='', request=None):
    """Transition a company through the employer verification workflow with full history & notification."""
    valid_statuses = set(Company.VerificationStatus.values)
    if new_status not in valid_statuses:
        raise ValidationError('Invalid verification status selected.')

    cleaned_notes = (notes or '').strip()
    cleaned_reason = (reason or '').strip()

    if new_status == Company.VerificationStatus.REJECTED and not cleaned_reason:
        raise ValidationError('Please provide a reason when rejecting a company verification.')
    if new_status == Company.VerificationStatus.REQUIRES_CORRECTION and not (cleaned_notes or cleaned_reason):
        raise ValidationError('Please provide notes or requested corrections for the employer.')

    action_map = {
        Company.VerificationStatus.UNDER_REVIEW: AdminAuditLog.ActionType.COMPANY_UNDER_REVIEW,
        Company.VerificationStatus.VERIFIED: AdminAuditLog.ActionType.COMPANY_VERIFIED,
        Company.VerificationStatus.REJECTED: AdminAuditLog.ActionType.COMPANY_REJECTED,
        Company.VerificationStatus.REQUIRES_CORRECTION: AdminAuditLog.ActionType.COMPANY_CORRECTION,
        Company.VerificationStatus.PENDING: AdminAuditLog.ActionType.COMPANY_UNDER_REVIEW,
    }

    with transaction.atomic():
        locked = Company.objects.select_for_update().get(pk=company.pk)
        previous_status = locked.verification_status
        locked.verification_status = new_status
        locked.is_verified = new_status == Company.VerificationStatus.VERIFIED
        locked.verification_notes = cleaned_notes
        locked.rejection_reason = cleaned_reason if new_status == Company.VerificationStatus.REJECTED else ''
        locked.reviewed_by = actor
        locked.reviewed_at = timezone.now()
        locked.save()

        CompanyVerificationHistory.objects.create(
            company=locked,
            previous_status=previous_status,
            new_status=new_status,
            reviewed_by=actor,
            notes=cleaned_notes,
            reason=cleaned_reason,
        )

        log_admin_action(
            actor=actor,
            action_type=action_map[new_status],
            target_model='Company',
            target_id=locked.pk,
            target_repr=locked.name,
            details=f'Status: {previous_status} -> {new_status}. {cleaned_reason or cleaned_notes}'.strip(),
            request=request,
        )

    if locked.owner is not None:
        status_label = locked.get_verification_status_display()
        detail_msg = cleaned_reason or cleaned_notes
        msg = f'Verification status for {locked.name} is now "{status_label}".'
        if detail_msg:
            msg = f'{msg} Note: {detail_msg}'
        create_notification(
            user=locked.owner,
            title=f'Company Verification: {status_label}',
            message=msg,
            notification_type=CandidateNotification.NotificationType.EMPLOYER_VERIFICATION,
            category=CandidateNotification.Category.VERIFICATION,
            related_company=locked,
            action_url=reverse('employer_company:detail'),
        )

    return locked


def moderate_job(*, job, actor, action, notes='', reason='', request=None):
    """Apply an administrative moderation or lifecycle action to a job posting."""
    cleaned_notes = (notes or '').strip()
    cleaned_reason = (reason or '').strip()

    with transaction.atomic():
        locked = Job.objects.select_for_update().select_related('company', 'company__owner').get(pk=job.pk)
        now = timezone.now()

        if action == 'approve':
            locked.moderation_status = Job.ModerationStatus.APPROVED
            locked.moderation_notes = cleaned_notes
            locked.rejection_reason = ''
            locked.moderated_by = actor
            locked.moderated_at = now
            audit_action = AdminAuditLog.ActionType.JOB_APPROVED
            notif_msg = f'Your job posting "{locked.title}" has been approved.'
        elif action == 'reject':
            if not cleaned_reason:
                raise ValidationError('Please enter a reason when rejecting a job posting.')
            locked.moderation_status = Job.ModerationStatus.REJECTED
            locked.moderation_notes = cleaned_notes
            locked.rejection_reason = cleaned_reason
            locked.moderated_by = actor
            locked.moderated_at = now
            audit_action = AdminAuditLog.ActionType.JOB_REJECTED
            notif_msg = f'Your job posting "{locked.title}" was rejected. Reason: {cleaned_reason}'
        elif action == 'request_correction':
            if not (cleaned_notes or cleaned_reason):
                raise ValidationError('Please specify the corrections required for this job posting.')
            locked.moderation_status = Job.ModerationStatus.REQUIRES_CORRECTION
            locked.moderation_notes = cleaned_notes or cleaned_reason
            locked.rejection_reason = ''
            locked.moderated_by = actor
            locked.moderated_at = now
            audit_action = AdminAuditLog.ActionType.JOB_CORRECTION
            notif_msg = f'Corrections requested for "{locked.title}": {locked.moderation_notes}'
        elif action == 'deactivate':
            locked.status = Job.Status.INACTIVE
            locked.is_active = False
            locked.moderation_notes = cleaned_notes or locked.moderation_notes
            locked.moderated_by = actor
            locked.moderated_at = now
            audit_action = AdminAuditLog.ActionType.JOB_DEACTIVATED
            notif_msg = f'Your job posting "{locked.title}" was deactivated by an administrator.'
            if cleaned_notes:
                notif_msg = f'{notif_msg} Note: {cleaned_notes}'
        elif action == 'close':
            locked.status = Job.Status.CLOSED
            locked.is_active = False
            locked.moderated_by = actor
            locked.moderated_at = now
            audit_action = AdminAuditLog.ActionType.JOB_CLOSED
            notif_msg = f'Your job posting "{locked.title}" has been closed by an administrator.'
        else:
            raise ValidationError('Invalid moderation action requested.')

        locked.save()
        log_admin_action(
            actor=actor,
            action_type=audit_action,
            target_model='Job',
            target_id=locked.pk,
            target_repr=f'{locked.title} ({locked.company.name})',
            details=cleaned_reason or cleaned_notes or f'Action: {action}',
            request=request,
        )

    if locked.company.owner is not None:
        create_notification(
            user=locked.company.owner,
            title=f'Job Moderation Update: {locked.title}',
            message=notif_msg,
            notification_type=CandidateNotification.NotificationType.JOB_MODERATION,
            category=CandidateNotification.Category.MODERATION,
            related_job=locked,
            related_company=locked.company,
            action_url=reverse('employer:job_edit', args=[locked.pk]),
        )

    return locked


def resolve_job_report(
    *,
    report,
    actor,
    new_status,
    resolution_note='',
    deactivate_job=False,
    assigned_to=None,
    request=None,
):
    """Assign, resolve, or dismiss a JobReport with optional job deactivation and notifications."""
    if new_status not in set(JobReport.Status.values):
        raise ValidationError('Invalid report status selected.')

    cleaned_note = (resolution_note or '').strip()
    if new_status in (JobReport.Status.RESOLVED, JobReport.Status.DISMISSED) and not cleaned_note:
        raise ValidationError('Please add a resolution note before resolving or dismissing a report.')

    with transaction.atomic():
        locked = JobReport.objects.select_for_update().select_related(
            'job',
            'job__company',
            'job__company__owner',
            'reporter',
        ).get(pk=report.pk)
        locked.status = new_status
        locked.resolution_note = cleaned_note
        locked.reviewed_by = actor
        locked.reviewed_at = timezone.now()
        if assigned_to is not None:
            locked.assigned_to = assigned_to
        locked.save()

        if deactivate_job and locked.job.status != Job.Status.INACTIVE:
            locked.job.status = Job.Status.INACTIVE
            locked.job.is_active = False
            locked.job.moderation_notes = cleaned_note or 'Deactivated following user report review.'
            locked.job.moderated_by = actor
            locked.job.moderated_at = timezone.now()
            locked.job.save()
            log_admin_action(
                actor=actor,
                action_type=AdminAuditLog.ActionType.JOB_DEACTIVATED,
                target_model='Job',
                target_id=locked.job_id,
                target_repr=locked.job.title,
                details=f'Deactivated via JobReport #{locked.pk}: {cleaned_note}',
                request=request,
            )

        action_map = {
            JobReport.Status.OPEN: AdminAuditLog.ActionType.REPORT_ASSIGNED,
            JobReport.Status.UNDER_REVIEW: AdminAuditLog.ActionType.REPORT_ASSIGNED,
            JobReport.Status.RESOLVED: AdminAuditLog.ActionType.REPORT_RESOLVED,
            JobReport.Status.DISMISSED: AdminAuditLog.ActionType.REPORT_DISMISSED,
        }
        log_admin_action(
            actor=actor,
            action_type=action_map[new_status],
            target_model='JobReport',
            target_id=locked.pk,
            target_repr=f'Report #{locked.pk}: {locked.job.title}',
            details=cleaned_note or f'Status updated to {new_status}',
            request=request,
        )

    create_notification(
        user=locked.reporter,
        title=f'Report Update: {locked.job.title}',
        message=f'Your report regarding "{locked.job.title}" is now "{locked.get_status_display()}".'
        + (f' Summary: {cleaned_note}' if cleaned_note else ''),
        notification_type=CandidateNotification.NotificationType.JOB_REPORT,
        category=CandidateNotification.Category.REPORT,
        related_job=locked.job,
    )

    if deactivate_job and locked.job.company.owner is not None:
        create_notification(
            user=locked.job.company.owner,
            title=f'Job Deactivated After Review: {locked.job.title}',
            message=f'Your job "{locked.job.title}" was deactivated following a moderation review. {cleaned_note}'.strip(),
            notification_type=CandidateNotification.NotificationType.JOB_MODERATION,
            category=CandidateNotification.Category.MODERATION,
            related_job=locked.job,
            action_url=reverse('employer:job_edit', args=[locked.job_id]),
        )

    return locked


def resolve_date_range(range_key='30d', start_date_str='', end_date_str=''):
    """Parse and validate analytics date filters, returning (range_key, start_dt, end_dt, start_date, end_date, use_monthly)."""
    today = timezone.localdate()
    valid_ranges = {'7d', '30d', '90d', '12m', 'custom'}
    if range_key not in valid_ranges:
        range_key = '30d'

    if range_key == 'custom' and start_date_str and end_date_str:
        try:
            start_d = date.fromisoformat(start_date_str)
            end_d = date.fromisoformat(end_date_str)
            if end_d < start_d:
                start_d, end_d = end_d, start_d
        except ValueError:
            range_key = '30d'
            start_d = today - timedelta(days=29)
            end_d = today
    elif range_key == '7d':
        start_d = today - timedelta(days=6)
        end_d = today
    elif range_key == '90d':
        start_d = today - timedelta(days=89)
        end_d = today
    elif range_key == '12m':
        start_d = (today.replace(day=1) - timedelta(days=335)).replace(day=1)
        end_d = today
    else:
        range_key = '30d'
        start_d = today - timedelta(days=29)
        end_d = today

    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(start_d, datetime.min.time()), tz)
    end_dt = timezone.make_aware(datetime.combine(end_d, datetime.max.time()), tz)
    use_monthly = (end_d - start_d).days > 62
    return range_key, start_dt, end_dt, start_d, end_d, use_monthly


def get_analytics_payload(range_key='30d', start_date_str='', end_date_str=''):
    """Query real database metrics for all 9 interactive Admin Analytics charts."""
    range_key, start_dt, end_dt, start_d, end_d, use_monthly = resolve_date_range(
        range_key, start_date_str, end_date_str
    )
    trunc_fn = TruncMonth if use_monthly else TruncDate
    label_fmt = '%b %Y' if use_monthly else '%b %d'

    # 1. User registration growth
    user_series = (
        User.objects.filter(date_joined__range=(start_dt, end_dt))
        .annotate(bucket=trunc_fn('date_joined'))
        .values('bucket')
        .annotate(total=Count('id'))
        .order_by('bucket')
    )
    user_growth_labels = [row['bucket'].strftime(label_fmt) for row in user_series if row['bucket']]
    user_growth_values = [row['total'] for row in user_series if row['bucket']]

    # 2. Candidate vs Employer distribution
    role_counts = dict(
        UserProfile.objects.values_list('role').annotate(total=Count('id'))
    )
    role_distribution = {
        'labels': ['Candidates', 'Employers'],
        'values': [
            role_counts.get(UserProfile.Role.CANDIDATE, 0),
            role_counts.get(UserProfile.Role.EMPLOYER, 0),
        ],
    }

    # 3. Job posting trends (monthly or daily depending on filter, always grouped by month for 12m/90d)
    job_series = (
        Job.objects.filter(created_at__range=(start_dt, end_dt))
        .annotate(bucket=TruncMonth('created_at') if use_monthly else TruncDate('created_at'))
        .values('bucket')
        .annotate(total=Count('id'))
        .order_by('bucket')
    )
    job_trend_labels = [row['bucket'].strftime(label_fmt) for row in job_series if row['bucket']]
    job_trend_values = [row['total'] for row in job_series if row['bucket']]

    # 4. Application trends
    app_series = (
        JobApplication.objects.filter(created_at__range=(start_dt, end_dt))
        .annotate(bucket=TruncMonth('created_at') if use_monthly else TruncDate('created_at'))
        .values('bucket')
        .annotate(total=Count('id'))
        .order_by('bucket')
    )
    app_trend_labels = [row['bucket'].strftime(label_fmt) for row in app_series if row['bucket']]
    app_trend_values = [row['total'] for row in app_series if row['bucket']]

    # 5. Application status distribution
    app_status_raw = dict(
        JobApplication.objects.filter(created_at__range=(start_dt, end_dt))
        .values_list('status')
        .annotate(total=Count('id'))
    )
    app_status_labels = []
    app_status_values = []
    for code, label in JobApplication.Status.choices:
        cnt = app_status_raw.get(code, 0)
        if cnt > 0:
            app_status_labels.append(label)
            app_status_values.append(cnt)

    # 6. Company verification status distribution
    comp_status_raw = dict(
        Company.objects.values_list('verification_status').annotate(total=Count('id'))
    )
    comp_status_labels = [label for _, label in Company.VerificationStatus.choices]
    comp_status_values = [comp_status_raw.get(code, 0) for code, _ in Company.VerificationStatus.choices]

    # 7. Active vs Inactive jobs
    today = timezone.localdate()
    active_jobs_count = Job.objects.published_eligible().count()
    total_jobs_count = Job.objects.count()
    inactive_jobs_count = max(0, total_jobs_count - active_jobs_count)

    # 8. Top job categories
    top_cats = (
        JobCategory.objects.annotate(job_count=Count('jobs'))
        .filter(job_count__gt=0)
        .order_by('-job_count', 'name')[:8]
    )
    top_categories = {
        'labels': [c.name for c in top_cats],
        'values': [c.job_count for c in top_cats],
    }

    # 9. Recent platform activity
    recent_audit_logs = AdminAuditLog.objects.select_related('actor')[:8]
    recent_reports = JobReport.objects.select_related('job', 'reporter')[:5]

    return {
        'range_key': range_key,
        'start_date': start_d.isoformat(),
        'end_date': end_d.isoformat(),
        'charts': {
            'user_growth': {'labels': user_growth_labels, 'values': user_growth_values},
            'role_distribution': role_distribution,
            'job_trends': {'labels': job_trend_labels, 'values': job_trend_values},
            'application_trends': {'labels': app_trend_labels, 'values': app_trend_values},
            'application_statuses': {'labels': app_status_labels, 'values': app_status_values},
            'company_verification': {'labels': comp_status_labels, 'values': comp_status_values},
            'active_vs_inactive_jobs': {
                'labels': ['Active & Approved', 'Inactive / Pending / Closed'],
                'values': [active_jobs_count, inactive_jobs_count],
            },
            'top_categories': top_categories,
        },
        'summary_kpis': {
            'users_in_range': User.objects.filter(date_joined__range=(start_dt, end_dt)).count(),
            'jobs_in_range': Job.objects.filter(created_at__range=(start_dt, end_dt)).count(),
            'apps_in_range': JobApplication.objects.filter(created_at__range=(start_dt, end_dt)).count(),
            'reports_in_range': JobReport.objects.filter(created_at__range=(start_dt, end_dt)).count(),
        },
        'recent_audit_logs': recent_audit_logs,
        'recent_reports': recent_reports,
    }
