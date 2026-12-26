from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from accounts.models import CandidateNotification, UserProfile
from communications.models import DirectMessage
from jobs.models import JobApplication
from .models import Company


def employer_required(view_func):
    """Require an authenticated user whose UserProfile role is EMPLOYER."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        profile = getattr(request.user, 'profile', None)
        if profile is None or profile.role != UserProfile.Role.EMPLOYER:
            raise PermissionDenied('Only employer accounts can access this workspace.')
        return view_func(request, *args, **kwargs)

    return _wrapped


def get_owned_company(user):
    """Return the Company strictly owned by the authenticated employer, or None."""
    if not user or not user.is_authenticated:
        return None
    return Company.objects.filter(owner=user).first()


def get_employer_dashboard_context(request, active_nav, extra=None):
    """Build shared sidebar, topbar, and company-scoped counts for the employer workspace."""
    user = request.user
    company = get_owned_company(user)
    display_name = user.get_full_name().strip() or user.username
    name_parts = [part[0] for part in display_name.split() if part]
    initials = ''.join(name_parts[:2]).upper() or 'EM'

    nav_jobs_count = company.jobs.count() if company is not None else 0
    nav_applications_count = (
        JobApplication.objects.filter(job__company=company).count()
        if company is not None
        else 0
    )
    notifications_qs = CandidateNotification.objects.filter(user=user)
    unread_messages_count = DirectMessage.objects.filter(receiver=user, is_read=False).count()

    context = {
        'active_nav': active_nav,
        'profile': getattr(user, 'profile', None),
        'company': company,
        'employer_display_name': display_name,
        'employer_initials': initials,
        'nav_jobs_count': nav_jobs_count,
        'nav_applications_count': nav_applications_count,
        'unread_messages_count': unread_messages_count,
        'unread_notifications_count': notifications_qs.filter(is_read=False).count(),
        'topbar_notifications': notifications_qs.select_related('related_job', 'related_application', 'related_company')[:5],
    }
    if extra:
        context.update(extra)
    return context
