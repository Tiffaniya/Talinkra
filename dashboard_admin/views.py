import json

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.models import CandidateNotification, UserProfile
from communications.services import create_notification
from companies.models import Company
from jobs.models import Job, JobApplication, JobCategory, JobReport
from .forms import AdminAnnouncementForm, AdminUserEditForm, PlatformSettingsForm
from .models import AdminAuditLog, PlatformSettings
from .permissions import talinkra_admin_required
from .services import (
    get_analytics_payload,
    log_admin_action,
    moderate_job,
    resolve_job_report,
    verify_company,
)

User = get_user_model()


def _safe_admin_next_url(request, fallback='admin_dashboard:overview'):
    next_url = request.POST.get('next') or request.GET.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return reverse(fallback)


def _admin_context(request, active_nav, extra=None):
    user = request.user
    display_name = user.get_full_name().strip() or user.username
    name_parts = [p[0] for p in display_name.split() if p]
    initials = ''.join(name_parts[:2]).upper() or 'AD'

    notif_qs = CandidateNotification.objects.filter(user=user)
    pending_verifications_count = Company.objects.filter(
        verification_status__in=[
            Company.VerificationStatus.PENDING,
            Company.VerificationStatus.UNDER_REVIEW,
            Company.VerificationStatus.REQUIRES_CORRECTION,
        ]
    ).count()
    pending_job_approvals_count = Job.objects.filter(
        moderation_status__in=[
            Job.ModerationStatus.PENDING,
            Job.ModerationStatus.REQUIRES_CORRECTION,
        ]
    ).count()
    open_reports_count = JobReport.objects.filter(
        status__in=[JobReport.Status.OPEN, JobReport.Status.UNDER_REVIEW]
    ).count()

    ctx = {
        'active_nav': active_nav,
        'admin_display_name': display_name,
        'admin_initials': initials,
        'unread_notifications_count': notif_qs.filter(is_read=False).count(),
        'topbar_notifications': notif_qs.select_related('related_job', 'related_company')[:5],
        'nav_pending_verifications': pending_verifications_count,
        'nav_pending_jobs': pending_job_approvals_count,
        'nav_open_reports': open_reports_count,
    }
    if extra:
        ctx.update(extra)
    return ctx


@talinkra_admin_required
def overview_view(request):
    """Admin overview dashboard with live database KPIs and recent activity."""
    total_users = User.objects.count()
    total_candidates = UserProfile.objects.filter(role=UserProfile.Role.CANDIDATE).count()
    total_employers = UserProfile.objects.filter(role=UserProfile.Role.EMPLOYER).count()
    total_companies = Company.objects.count()
    verified_companies = Company.objects.filter(
        verification_status=Company.VerificationStatus.VERIFIED
    ).count()
    pending_verifications = Company.objects.filter(
        verification_status__in=[
            Company.VerificationStatus.PENDING,
            Company.VerificationStatus.UNDER_REVIEW,
            Company.VerificationStatus.REQUIRES_CORRECTION,
        ]
    ).count()

    total_jobs = Job.objects.count()
    published_jobs = Job.objects.published_eligible().count()
    pending_job_approvals = Job.objects.filter(
        moderation_status=Job.ModerationStatus.PENDING
    ).count()
    rejected_jobs = Job.objects.filter(
        moderation_status=Job.ModerationStatus.REJECTED
    ).count()

    total_applications = JobApplication.objects.count()
    accepted_applications = JobApplication.objects.filter(
        status__in=[JobApplication.Status.ACCEPTED, JobApplication.Status.HIRED]
    ).count()

    recent_registrations = (
        User.objects.select_related('profile', 'owned_company')
        .order_by('-date_joined')[:6]
    )
    recent_jobs = (
        Job.objects.select_related('company', 'category')
        .order_by('-created_at')[:6]
    )
    recent_applications = (
        JobApplication.objects.select_related('job', 'job__company', 'applicant')
        .order_by('-created_at')[:6]
    )
    recent_reports = (
        JobReport.objects.select_related('job', 'job__company', 'reporter')
        .order_by('-created_at')[:6]
    )

    return render(
        request,
        'admin_dashboard/overview.html',
        _admin_context(
            request,
            'overview',
            {
                'stats': {
                    'total_users': total_users,
                    'total_candidates': total_candidates,
                    'total_employers': total_employers,
                    'total_companies': total_companies,
                    'verified_companies': verified_companies,
                    'pending_verifications': pending_verifications,
                    'total_jobs': total_jobs,
                    'published_jobs': published_jobs,
                    'pending_job_approvals': pending_job_approvals,
                    'rejected_jobs': rejected_jobs,
                    'total_applications': total_applications,
                    'accepted_applications': accepted_applications,
                },
                'recent_registrations': recent_registrations,
                'recent_jobs': recent_jobs,
                'recent_applications': recent_applications,
                'recent_reports': recent_reports,
            },
        ),
    )


@talinkra_admin_required
def users_list_view(request):
    """Search, filter, paginate, and inspect registered candidates and employers."""
    query = request.GET.get('q', '').strip()
    role = request.GET.get('role', '').strip()
    status_filter = request.GET.get('status', '').strip()

    users_qs = (
        User.objects.select_related('profile', 'profile__company', 'owned_company')
        .order_by('-date_joined')
    )
    if query:
        users_qs = users_qs.filter(
            Q(username__icontains=query)
            | Q(email__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
        )

    if role in (UserProfile.Role.CANDIDATE, UserProfile.Role.EMPLOYER):
        users_qs = users_qs.filter(profile__role=role)
    elif role == 'admin':
        users_qs = users_qs.filter(Q(is_superuser=True) | Q(is_staff=True))
    else:
        role = ''

    if status_filter == 'active':
        users_qs = users_qs.filter(is_active=True)
    elif status_filter == 'inactive':
        users_qs = users_qs.filter(is_active=False)
    else:
        status_filter = ''

    paginator = Paginator(users_qs, 15)
    page_obj = paginator.get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)

    return render(
        request,
        'admin_dashboard/users.html',
        _admin_context(
            request,
            'users',
            {
                'users_page': page_obj.object_list,
                'page_obj': page_obj,
                'total_results': paginator.count,
                'pagination_query': params.urlencode(),
                'query': query,
                'selected_role': role,
                'selected_status': status_filter,
                'has_filters': bool(query or role or status_filter),
            },
        ),
    )


@talinkra_admin_required
def user_detail_view(request, pk):
    """Inspect user profile details and edit permitted fields (never passwords)."""
    target_user = get_object_or_404(
        User.objects.select_related('profile', 'profile__company', 'owned_company'),
        pk=pk,
    )
    if request.method == 'POST':
        form = AdminUserEditForm(request.POST, instance=target_user)
        if form.is_valid():
            updated = form.save()
            log_admin_action(
                actor=request.user,
                action_type=AdminAuditLog.ActionType.USER_EDITED,
                target_model='User',
                target_id=updated.pk,
                target_repr=updated.username,
                details='Updated permitted profile fields via Admin Dashboard.',
                request=request,
            )
            messages.success(request, f'Account details for {updated.username} were updated.')
            return redirect('admin_dashboard:user_detail', pk=updated.pk)
    else:
        form = AdminUserEditForm(instance=target_user)

    profile = getattr(target_user, 'profile', None)
    company = getattr(target_user, 'owned_company', None) or (profile.company if profile else None)
    applications_count = JobApplication.objects.filter(applicant=target_user).count()

    return render(
        request,
        'admin_dashboard/user_detail.html',
        _admin_context(
            request,
            'users',
            {
                'target_user': target_user,
                'target_profile': profile,
                'target_company': company,
                'applications_count': applications_count,
                'form': form,
            },
        ),
    )


@talinkra_admin_required
@require_POST
def user_toggle_active_view(request, pk):
    """Activate or deactivate a user account with self-lockout and last-superuser safeguards."""
    target_user = get_object_or_404(User, pk=pk)
    if target_user.pk == request.user.pk:
        messages.error(request, 'You cannot deactivate your own administrator account.')
        return redirect(_safe_admin_next_url(request, 'admin_dashboard:users'))

    if target_user.is_active and target_user.is_superuser:
        other_active_superusers = User.objects.filter(is_superuser=True, is_active=True).exclude(pk=target_user.pk).exists()
        if not other_active_superusers:
            messages.error(request, 'Cannot deactivate the last active superuser account.')
            return redirect(_safe_admin_next_url(request, 'admin_dashboard:users'))

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=['is_active'])

    action_type = (
        AdminAuditLog.ActionType.USER_ACTIVATED
        if target_user.is_active
        else AdminAuditLog.ActionType.USER_DEACTIVATED
    )
    log_admin_action(
        actor=request.user,
        action_type=action_type,
        target_model='User',
        target_id=target_user.pk,
        target_repr=target_user.username,
        details=f'Account is_active set to {target_user.is_active}.',
        request=request,
    )
    state_label = 'activated' if target_user.is_active else 'deactivated'
    messages.success(request, f'Account "{target_user.username}" has been {state_label}.')
    return redirect(_safe_admin_next_url(request, 'admin_dashboard:users'))


@talinkra_admin_required
def companies_list_view(request):
    """List, search, and filter registered companies."""
    query = request.GET.get('q', '').strip()
    verified_filter = request.GET.get('verified', '').strip()
    status_filter = request.GET.get('verification_status', '').strip()

    companies_qs = (
        Company.objects.select_related('owner', 'reviewed_by')
        .annotate(jobs_count=Count('jobs'))
        .order_by('-created_at')
    )
    if query:
        companies_qs = companies_qs.filter(
            Q(name__icontains=query)
            | Q(industry__icontains=query)
            | Q(location__icontains=query)
            | Q(owner__username__icontains=query)
            | Q(owner__email__icontains=query)
        )

    if verified_filter == 'verified':
        companies_qs = companies_qs.filter(is_verified=True)
    elif verified_filter == 'unverified':
        companies_qs = companies_qs.filter(is_verified=False)
    else:
        verified_filter = ''

    if status_filter in set(Company.VerificationStatus.values):
        companies_qs = companies_qs.filter(verification_status=status_filter)
    else:
        status_filter = ''

    paginator = Paginator(companies_qs, 12)
    page_obj = paginator.get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)

    return render(
        request,
        'admin_dashboard/companies.html',
        _admin_context(
            request,
            'companies',
            {
                'companies': page_obj.object_list,
                'page_obj': page_obj,
                'total_results': paginator.count,
                'pagination_query': params.urlencode(),
                'query': query,
                'selected_verified': verified_filter,
                'selected_status': status_filter,
                'verification_statuses': Company.VerificationStatus.choices,
                'has_filters': bool(query or verified_filter or status_filter),
            },
        ),
    )


@talinkra_admin_required
def company_detail_view(request, pk):
    """View company profile, owner, posted jobs, verification history, and moderation controls."""
    company = get_object_or_404(
        Company.objects.select_related('owner', 'reviewed_by'),
        pk=pk,
    )
    jobs = company.jobs.select_related('category').order_by('-created_at')
    history = company.verification_history.select_related('reviewed_by').all()

    return render(
        request,
        'admin_dashboard/company_detail.html',
        _admin_context(
            request,
            'companies',
            {
                'company': company,
                'company_jobs': jobs,
                'verification_history': history,
                'verification_statuses': Company.VerificationStatus.choices,
            },
        ),
    )


@talinkra_admin_required
def employer_verification_list_view(request):
    """Dedicated queue for reviewing employer/company verification requests."""
    status_filter = request.GET.get('status', '').strip()
    query = request.GET.get('q', '').strip()

    companies_qs = (
        Company.objects.select_related('owner', 'reviewed_by')
        .annotate(jobs_count=Count('jobs'))
        .order_by('-updated_at')
    )
    if status_filter in set(Company.VerificationStatus.values):
        companies_qs = companies_qs.filter(verification_status=status_filter)
    elif status_filter == 'all':
        pass
    else:
        status_filter = 'actionable'
        companies_qs = companies_qs.filter(
            verification_status__in=[
                Company.VerificationStatus.PENDING,
                Company.VerificationStatus.UNDER_REVIEW,
                Company.VerificationStatus.REQUIRES_CORRECTION,
            ]
        )

    if query:
        companies_qs = companies_qs.filter(
            Q(name__icontains=query)
            | Q(owner__username__icontains=query)
            | Q(owner__email__icontains=query)
            | Q(registration_number__icontains=query)
        )

    paginator = Paginator(companies_qs, 12)
    page_obj = paginator.get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)

    return render(
        request,
        'admin_dashboard/employer_verification.html',
        _admin_context(
            request,
            'employer_verification',
            {
                'companies': page_obj.object_list,
                'page_obj': page_obj,
                'total_results': paginator.count,
                'pagination_query': params.urlencode(),
                'selected_status': status_filter,
                'query': query,
                'verification_statuses': Company.VerificationStatus.choices,
            },
        ),
    )


@talinkra_admin_required
@require_POST
def employer_verification_action_view(request, pk):
    """Process an employer verification status transition."""
    company = get_object_or_404(Company.objects.select_related('owner'), pk=pk)
    new_status = (request.POST.get('verification_status') or '').strip()
    notes = request.POST.get('verification_notes', '')
    reason = request.POST.get('rejection_reason', '')

    try:
        updated = verify_company(
            company=company,
            actor=request.user,
            new_status=new_status,
            notes=notes,
            reason=reason,
            request=request,
        )
    except ValidationError as exc:
        messages.error(request, exc.messages[0] if exc.messages else 'Could not update verification status.')
    else:
        messages.success(
            request,
            f'"{updated.name}" verification status updated to {updated.get_verification_status_display()}.',
        )

    return redirect(_safe_admin_next_url(request, 'admin_dashboard:employer_verification'))


@talinkra_admin_required
def jobs_list_view(request):
    """Admin job management list with search and status/category/work_mode/date filters."""
    query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()
    moderation_filter = request.GET.get('moderation_status', '').strip()
    category_slug = request.GET.get('category', '').strip()
    work_mode = request.GET.get('work_mode', '').strip()
    date_from = request.GET.get('date_from', '').strip()

    jobs_qs = (
        Job.objects.select_related('company', 'category', 'moderated_by')
        .annotate(applications_count=Count('applications'))
        .order_by('-created_at')
    )
    if query:
        jobs_qs = jobs_qs.filter(Q(title__icontains=query) | Q(company__name__icontains=query))
    if status_filter in set(Job.Status.values):
        jobs_qs = jobs_qs.filter(status=status_filter)
    else:
        status_filter = ''
    if moderation_filter in set(Job.ModerationStatus.values):
        jobs_qs = jobs_qs.filter(moderation_status=moderation_filter)
    else:
        moderation_filter = ''
    if category_slug:
        jobs_qs = jobs_qs.filter(category__slug=category_slug)
    if work_mode in set(Job.WorkMode.values):
        jobs_qs = jobs_qs.filter(work_mode=work_mode)
    else:
        work_mode = ''
    if date_from:
        jobs_qs = jobs_qs.filter(created_at__date__gte=date_from)

    paginator = Paginator(jobs_qs, 15)
    page_obj = paginator.get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)

    return render(
        request,
        'admin_dashboard/jobs.html',
        _admin_context(
            request,
            'jobs',
            {
                'jobs': page_obj.object_list,
                'page_obj': page_obj,
                'total_results': paginator.count,
                'pagination_query': params.urlencode(),
                'query': query,
                'selected_status': status_filter,
                'selected_moderation': moderation_filter,
                'selected_category': category_slug,
                'selected_work_mode': work_mode,
                'date_from': date_from,
                'categories': JobCategory.objects.order_by('display_order', 'name'),
                'status_choices': Job.Status.choices,
                'moderation_choices': Job.ModerationStatus.choices,
                'work_modes': Job.WorkMode.choices,
                'has_filters': bool(query or status_filter or moderation_filter or category_slug or work_mode or date_from),
            },
        ),
    )


@talinkra_admin_required
def job_detail_view(request, pk):
    """Detailed administrative view of a job posting with moderation and lifecycle controls."""
    job = get_object_or_404(
        Job.objects.select_related('company', 'company__owner', 'category', 'moderated_by'),
        pk=pk,
    )
    reports = job.reports.select_related('reporter', 'reviewed_by').all()
    applications_count = job.applications.count()

    return render(
        request,
        'admin_dashboard/job_detail.html',
        _admin_context(
            request,
            'jobs',
            {
                'job': job,
                'reports': reports,
                'applications_count': applications_count,
            },
        ),
    )


@talinkra_admin_required
def job_approvals_list_view(request):
    """Queue of jobs pending approval or requiring corrections."""
    filter_mode = request.GET.get('status', '').strip()
    jobs_qs = (
        Job.objects.select_related('company', 'category', 'moderated_by')
        .annotate(applications_count=Count('applications'))
        .order_by('-updated_at')
    )
    if filter_mode in set(Job.ModerationStatus.values):
        jobs_qs = jobs_qs.filter(moderation_status=filter_mode)
    elif filter_mode == 'all':
        pass
    else:
        filter_mode = 'queue'
        jobs_qs = jobs_qs.filter(
            moderation_status__in=[
                Job.ModerationStatus.PENDING,
                Job.ModerationStatus.REQUIRES_CORRECTION,
            ]
        )

    paginator = Paginator(jobs_qs, 12)
    page_obj = paginator.get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)

    return render(
        request,
        'admin_dashboard/job_approvals.html',
        _admin_context(
            request,
            'job_approvals',
            {
                'jobs': page_obj.object_list,
                'page_obj': page_obj,
                'total_results': paginator.count,
                'pagination_query': params.urlencode(),
                'selected_status': filter_mode,
                'moderation_choices': Job.ModerationStatus.choices,
            },
        ),
    )


@talinkra_admin_required
@require_POST
def job_moderate_view(request, pk):
    """Approve, reject, request correction, deactivate, or close a job posting."""
    job = get_object_or_404(Job.objects.select_related('company', 'company__owner'), pk=pk)
    action = (request.POST.get('action') or '').strip()
    notes = request.POST.get('moderation_notes', '')
    reason = request.POST.get('rejection_reason', '')

    try:
        updated = moderate_job(
            job=job,
            actor=request.user,
            action=action,
            notes=notes,
            reason=reason,
            request=request,
        )
    except ValidationError as exc:
        messages.error(request, exc.messages[0] if exc.messages else 'Moderation action failed.')
    else:
        messages.success(
            request,
            f'Updated "{updated.title}" ({updated.get_moderation_status_display()} / {updated.get_status_display()}).',
        )

    return redirect(_safe_admin_next_url(request, 'admin_dashboard:job_approvals'))


@talinkra_admin_required
def job_delete_view(request, pk):
    """Confirm and delete a job posting with immutable audit logging."""
    job = get_object_or_404(Job.objects.select_related('company'), pk=pk)
    if request.method == 'POST':
        with transaction.atomic():
            job_repr = f'{job.title} ({job.company.name})'
            job_id = job.pk
            job.delete()
            log_admin_action(
                actor=request.user,
                action_type=AdminAuditLog.ActionType.JOB_DELETED,
                target_model='Job',
                target_id=job_id,
                target_repr=job_repr,
                details='Deleted via Talinkra Admin Dashboard.',
                request=request,
            )
        messages.success(request, f'Job "{job_repr}" has been deleted and logged.')
        return redirect('admin_dashboard:jobs')

    return render(
        request,
        'admin_dashboard/job_confirm_delete.html',
        _admin_context(
            request,
            'jobs',
            {
                'job': job,
                'applications_count': job.applications.count(),
            },
        ),
    )


@talinkra_admin_required
def reports_list_view(request):
    """List and filter user-submitted job reports."""
    status_filter = request.GET.get('status', '').strip()
    reason_filter = request.GET.get('reason', '').strip()
    query = request.GET.get('q', '').strip()

    reports_qs = (
        JobReport.objects.select_related('job', 'job__company', 'reporter', 'assigned_to', 'reviewed_by')
        .order_by('-created_at')
    )
    if status_filter in set(JobReport.Status.values):
        reports_qs = reports_qs.filter(status=status_filter)
    else:
        status_filter = ''
    if reason_filter in set(JobReport.Reason.values):
        reports_qs = reports_qs.filter(reason=reason_filter)
    else:
        reason_filter = ''
    if query:
        reports_qs = reports_qs.filter(
            Q(job__title__icontains=query)
            | Q(job__company__name__icontains=query)
            | Q(reporter__username__icontains=query)
            | Q(details__icontains=query)
        )

    paginator = Paginator(reports_qs, 12)
    page_obj = paginator.get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)

    return render(
        request,
        'admin_dashboard/reports.html',
        _admin_context(
            request,
            'reports',
            {
                'reports': page_obj.object_list,
                'page_obj': page_obj,
                'total_results': paginator.count,
                'pagination_query': params.urlencode(),
                'selected_status': status_filter,
                'selected_reason': reason_filter,
                'query': query,
                'status_choices': JobReport.Status.choices,
                'reason_choices': JobReport.Reason.choices,
                'has_filters': bool(status_filter or reason_filter or query),
            },
        ),
    )


@talinkra_admin_required
def report_detail_view(request, pk):
    """Inspect a JobReport, assign review status, resolve/dismiss, and optionally deactivate the job."""
    report = get_object_or_404(
        JobReport.objects.select_related(
            'job',
            'job__company',
            'job__company__owner',
            'reporter',
            'assigned_to',
            'reviewed_by',
        ),
        pk=pk,
    )
    if request.method == 'POST':
        new_status = (request.POST.get('status') or '').strip()
        resolution_note = request.POST.get('resolution_note', '')
        deactivate_job = request.POST.get('deactivate_job') == 'on'
        assign_self = request.POST.get('assign_to_me') == 'on'

        try:
            updated = resolve_job_report(
                report=report,
                actor=request.user,
                new_status=new_status,
                resolution_note=resolution_note,
                deactivate_job=deactivate_job,
                assigned_to=request.user if assign_self else report.assigned_to,
                request=request,
            )
        except ValidationError as exc:
            messages.error(request, exc.messages[0] if exc.messages else 'Could not update report.')
        else:
            messages.success(
                request,
                f'Report #{updated.pk} updated to "{updated.get_status_display()}".',
            )
            return redirect('admin_dashboard:report_detail', pk=updated.pk)

    return render(
        request,
        'admin_dashboard/report_detail.html',
        _admin_context(
            request,
            'reports',
            {
                'report': report,
                'status_choices': JobReport.Status.choices,
            },
        ),
    )


@talinkra_admin_required
def analytics_view(request):
    """Interactive Admin Analytics dashboard powered by real ORM queries and Chart.js."""
    range_key = request.GET.get('range', '30d').strip()
    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()

    payload = get_analytics_payload(range_key, start_date_str, end_date_str)

    return render(
        request,
        'admin_dashboard/analytics.html',
        _admin_context(
            request,
            'analytics',
            {
                'analytics': payload,
                'charts_json': json.dumps(payload['charts']),
            },
        ),
    )


@talinkra_admin_required
def analytics_data_api(request):
    """JSON endpoint returning real database analytics series for the selected date range."""
    range_key = request.GET.get('range', '30d').strip()
    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()
    payload = get_analytics_payload(range_key, start_date_str, end_date_str)
    return JsonResponse(
        {
            'range_key': payload['range_key'],
            'start_date': payload['start_date'],
            'end_date': payload['end_date'],
            'summary_kpis': payload['summary_kpis'],
            'charts': payload['charts'],
        }
    )


@talinkra_admin_required
def notifications_view(request):
    """Admin notifications inbox plus platform announcement broadcasting."""
    filter_mode = request.GET.get('filter', 'all').strip()
    category_filter = request.GET.get('category', '').strip()

    if request.method == 'POST':
        announcement_form = AdminAnnouncementForm(request.POST)
        if announcement_form.is_valid():
            audience = announcement_form.cleaned_data['audience']
            title = announcement_form.cleaned_data['title']
            message = announcement_form.cleaned_data['message']
            action_url = announcement_form.cleaned_data['action_url']

            recipients_qs = User.objects.filter(is_active=True)
            if audience == 'candidates':
                recipients_qs = recipients_qs.filter(profile__role=UserProfile.Role.CANDIDATE)
            elif audience == 'employers':
                recipients_qs = recipients_qs.filter(profile__role=UserProfile.Role.EMPLOYER)

            recipients = list(recipients_qs.only('id'))
            notifications_to_create = [
                CandidateNotification(
                    user=u,
                    title=title,
                    message=message,
                    category=CandidateNotification.Category.ANNOUNCEMENT,
                    notification_type=CandidateNotification.NotificationType.ANNOUNCEMENT,
                    action_url=action_url,
                )
                for u in recipients
            ]
            CandidateNotification.objects.bulk_create(notifications_to_create, batch_size=500)
            log_admin_action(
                actor=request.user,
                action_type=AdminAuditLog.ActionType.ANNOUNCEMENT_SENT,
                target_model='CandidateNotification',
                target_repr=title,
                details=f'Audience: {audience}; Recipients: {len(notifications_to_create)}',
                request=request,
            )
            messages.success(
                request,
                f'Announcement sent to {len(notifications_to_create)} user(s).',
            )
            return redirect('admin_dashboard:notifications')
    else:
        announcement_form = AdminAnnouncementForm()

    base_qs = (
        CandidateNotification.objects.filter(user=request.user)
        .select_related('related_job', 'related_company', 'related_application')
        .order_by('-created_at')
    )
    total_notifications_count = base_qs.count()

    if filter_mode == 'unread':
        notifications_qs = base_qs.filter(is_read=False)
    else:
        filter_mode = 'all'
        notifications_qs = base_qs

    if category_filter in set(CandidateNotification.Category.values):
        notifications_qs = notifications_qs.filter(category=category_filter)
    else:
        category_filter = ''

    paginator = Paginator(notifications_qs, 12)
    page_obj = paginator.get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)

    return render(
        request,
        'admin_dashboard/notifications.html',
        _admin_context(
            request,
            'notifications',
            {
                'notifications': page_obj.object_list,
                'page_obj': page_obj,
                'pagination_query': params.urlencode(),
                'total_notifications_count': total_notifications_count,
                'filter_mode': filter_mode,
                'selected_category': category_filter,
                'categories': CandidateNotification.Category.choices,
                'announcement_form': announcement_form,
            },
        ),
    )


@talinkra_admin_required
@require_POST
def notification_mark_read_view(request, pk):
    notification = get_object_or_404(CandidateNotification, pk=pk, user=request.user)
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=['is_read'])
    return redirect(_safe_admin_next_url(request, 'admin_dashboard:notifications'))


@talinkra_admin_required
@require_POST
def notifications_mark_all_read_view(request):
    updated = CandidateNotification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    if updated:
        messages.success(request, f'Marked {updated} notification(s) as read.')
    return redirect(_safe_admin_next_url(request, 'admin_dashboard:notifications'))


@talinkra_admin_required
def settings_view(request):
    """Manage platform governance settings and review recent admin audit logs."""
    settings_obj = PlatformSettings.get_solo()
    if request.method == 'POST':
        form = PlatformSettingsForm(request.POST, instance=settings_obj)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.updated_by = request.user
            updated.save()
            log_admin_action(
                actor=request.user,
                action_type=AdminAuditLog.ActionType.SETTINGS_UPDATED,
                target_model='PlatformSettings',
                target_id=updated.pk,
                target_repr='Platform Settings',
                details=(
                    f'require_job_approval={updated.require_job_approval}, '
                    f'require_verified_company_to_publish={updated.require_verified_company_to_publish}, '
                    f'allow_job_reporting={updated.allow_job_reporting}, '
                    f'allow_messaging={updated.allow_candidate_employer_messaging}'
                ),
                request=request,
            )
            messages.success(request, 'Platform settings updated successfully.')
            return redirect('admin_dashboard:settings')
    else:
        form = PlatformSettingsForm(instance=settings_obj)

    audit_logs = AdminAuditLog.objects.select_related('actor')[:20]

    return render(
        request,
        'admin_dashboard/settings.html',
        _admin_context(
            request,
            'settings',
            {
                'form': form,
                'settings_obj': settings_obj,
                'audit_logs': audit_logs,
            },
        ),
    )
