from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.models import CandidateNotification
from companies.utils import employer_required, get_employer_dashboard_context, get_owned_company
from jobs.models import Job, JobApplication


def _safe_employer_next_url(request, fallback='employer:notifications'):
    next_url = request.POST.get('next') or request.GET.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return reverse(fallback)


@employer_required
def employer_dashboard_overview_view(request):
    """Employer Dashboard overview displaying live company, job, and application statistics."""
    company = get_owned_company(request.user)

    if company is not None:
        Job.close_expired_for_company(company)
        jobs_qs = company.jobs.select_related('category').order_by('-created_at')
        apps_qs = (
            JobApplication.objects.filter(job__company=company)
            .select_related('job', 'applicant')
            .order_by('-created_at')
        )
        total_jobs_count = jobs_qs.count()
        active_jobs_count = jobs_qs.filter(status=Job.Status.PUBLISHED, is_active=True).count()
        total_applications_count = apps_qs.count()
        new_applications_count = apps_qs.filter(status=JobApplication.Status.APPLIED).count()
        under_review_count = apps_qs.filter(status=JobApplication.Status.REVIEWING).count()
        shortlisted_count = apps_qs.filter(status=JobApplication.Status.SHORTLISTED).count()
        accepted_count = apps_qs.filter(status=JobApplication.Status.ACCEPTED).count()
        rejected_count = apps_qs.filter(status=JobApplication.Status.REJECTED).count()
        recent_jobs = jobs_qs[:5]
        recent_applications = apps_qs[:5]
    else:
        total_jobs_count = 0
        active_jobs_count = 0
        total_applications_count = 0
        new_applications_count = 0
        under_review_count = 0
        shortlisted_count = 0
        accepted_count = 0
        rejected_count = 0
        recent_jobs = []
        recent_applications = []

    return render(
        request,
        'employer/overview.html',
        get_employer_dashboard_context(
            request,
            'overview',
            {
                'total_jobs_count': total_jobs_count,
                'active_jobs_count': active_jobs_count,
                'total_applications_count': total_applications_count,
                'new_applications_count': new_applications_count,
                'under_review_count': under_review_count,
                'shortlisted_count': shortlisted_count,
                'accepted_count': accepted_count,
                'rejected_count': rejected_count,
                'recent_jobs': recent_jobs,
                'recent_applications': recent_applications,
            },
        ),
    )


@employer_required
def employer_notifications_view(request):
    """Display paginated database-backed in-app notifications for the logged-in employer."""
    filter_mode = request.GET.get('filter', 'all').strip()
    category_filter = request.GET.get('category', '').strip()
    base_qs = (
        CandidateNotification.objects.filter(user=request.user)
        .select_related('related_job', 'related_application', 'related_application__job', 'related_company')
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
    query_params = request.GET.copy()
    query_params.pop('page', None)

    return render(
        request,
        'employer/notifications.html',
        get_employer_dashboard_context(
            request,
            'notifications',
            {
                'notifications': page_obj.object_list,
                'page_obj': page_obj,
                'pagination_query': query_params.urlencode(),
                'total_notifications_count': total_notifications_count,
                'filter_mode': filter_mode,
                'selected_category': category_filter,
                'categories': CandidateNotification.Category.choices,
            },
        ),
    )


@employer_required
@require_POST
def employer_notification_mark_read_view(request, pk):
    """Mark a single employer notification as read."""
    notification = get_object_or_404(CandidateNotification, pk=pk, user=request.user)
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=['is_read'])
    return redirect(_safe_employer_next_url(request))


@employer_required
@require_POST
def employer_notifications_mark_all_read_view(request):
    """Mark all unread notifications for the logged-in employer as read."""
    updated = CandidateNotification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    if updated:
        messages.success(request, f'Marked {updated} notification{"s" if updated != 1 else ""} as read.')
    return redirect(_safe_employer_next_url(request))
