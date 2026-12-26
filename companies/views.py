from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from jobs.models import Job
from .models import Company


def company_list(request):
    """List registered companies with published open job counts."""
    today = timezone.localdate()
    eligible_filter = Q(
        jobs__status=Job.Status.PUBLISHED,
        jobs__is_active=True,
        jobs__moderation_status=Job.ModerationStatus.APPROVED,
    ) & (
        Q(jobs__application_deadline__isnull=True) | Q(jobs__application_deadline__gte=today)
    )
    companies = Company.objects.annotate(
        active_jobs_count=Count('jobs', filter=eligible_filter)
    ).order_by('-is_featured', 'name')
    return render(request, 'companies/company_list.html', {'companies': companies})


def company_detail(request, slug):
    """Display a company profile and its published open positions."""
    company = get_object_or_404(Company, slug=slug)
    open_jobs = Job.objects.published_eligible().filter(company=company).select_related('category')
    return render(request, 'companies/company_detail.html', {
        'company': company,
        'open_jobs': open_jobs,
    })
