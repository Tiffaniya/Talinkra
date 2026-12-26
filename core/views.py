from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.models import UserProfile
from companies.models import Company
from jobs.models import Job, JobApplication, JobCategory
from .forms import ContactMessageForm


def _get_live_platform_stats():
    """Return real database counts shared across the homepage and About page."""
    active_jobs_count = Job.objects.published_eligible().count()
    registered_companies_count = Company.objects.count()
    job_seekers_count = UserProfile.objects.filter(role=UserProfile.Role.CANDIDATE).count()
    successful_connections_count = JobApplication.objects.filter(
        status__in=[JobApplication.Status.ACCEPTED, JobApplication.Status.HIRED]
    ).count()

    return [
        {
            'label': 'Active Jobs',
            'value': active_jobs_count,
            'icon': 'bi-briefcase-fill',
            'empty_hint': 'Ready for employer listings',
            'live_hint': 'Open opportunities right now',
        },
        {
            'label': 'Registered Companies',
            'value': registered_companies_count,
            'icon': 'bi-buildings-fill',
            'empty_hint': 'Awaiting verified employers',
            'live_hint': 'Hiring teams on Talinkra',
        },
        {
            'label': 'Job Seekers',
            'value': job_seekers_count,
            'icon': 'bi-people-fill',
            'empty_hint': 'Open for candidate signups',
            'live_hint': 'Active candidate profiles',
        },
        {
            'label': 'Successful Connections',
            'value': successful_connections_count,
            'icon': 'bi-patch-check-fill',
            'empty_hint': 'Tracked from accepted applications',
            'live_hint': 'Verified candidate placements',
        },
    ]


def home(request):
    """Render the complete Talinkra homepage using real database queries."""
    today = timezone.localdate()
    eligible_job_filter = Q(
        jobs__status=Job.Status.PUBLISHED,
        jobs__is_active=True,
        jobs__moderation_status=Job.ModerationStatus.APPROVED,
    ) & (
        Q(jobs__application_deadline__isnull=True) | Q(jobs__application_deadline__gte=today)
    )

    featured_categories = (
        JobCategory.objects.filter(is_featured=True)
        .annotate(active_jobs_count=Count('jobs', filter=eligible_job_filter))
        .order_by('display_order', 'name')[:8]
    )

    latest_jobs = (
        Job.objects.published_eligible()
        .select_related('company', 'category')
        .order_by('-created_at')[:6]
    )

    featured_companies = (
        Company.objects.annotate(
            active_jobs_count=Count('jobs', filter=eligible_job_filter)
        )
        .order_by('-is_featured', '-created_at', 'name')[:6]
    )

    context = {
        'platform_stats': _get_live_platform_stats(),
        'featured_categories': featured_categories,
        'latest_jobs': latest_jobs,
        'featured_companies': featured_companies,
    }
    return render(request, 'home.html', context)


def about(request):
    """Render the Talinkra About Us page with live database metrics."""
    return render(
        request,
        'pages/about.html',
        {
            'platform_stats': _get_live_platform_stats(),
        },
    )


def contact(request):
    """Handle and persist public Contact Us form submissions."""
    if request.method == 'POST':
        form = ContactMessageForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                'Thank you for reaching out. Your message has been received and saved for review.',
            )
            return redirect('core:contact')
        messages.error(request, 'Please correct the highlighted fields before submitting.')
    else:
        initial = {}
        if request.user.is_authenticated:
            initial = {
                'full_name': request.user.get_full_name().strip() or request.user.username,
                'email': request.user.email,
            }
        form = ContactMessageForm(initial=initial)

    return render(request, 'pages/contact.html', {'form': form}, status=400 if request.method == 'POST' else 200)


def privacy(request):
    """Render the Talinkra Privacy Policy page."""
    return render(request, 'pages/privacy.html')


def terms(request):
    """Render the Talinkra Terms and Conditions page."""
    return render(request, 'pages/terms.html')


def faq(request):
    """Render the Talinkra Frequently Asked Questions page."""
    return render(request, 'pages/faq.html')
