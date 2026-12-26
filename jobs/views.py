from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.candidate_utils import candidate_required
from accounts.candidate_views import handle_candidate_job_application
from accounts.models import CandidateNotification, UserProfile
from communications.services import notify_admins
from dashboard_admin.models import PlatformSettings
from .forms import JobReportForm
from .models import Job, JobApplication, JobCategory, JobReport, SavedJob


def job_list(request):
    """Search, filter, sort, and paginate published and eligible job opportunities."""
    query = request.GET.get('q', '').strip()
    location = request.GET.get('location', '').strip()
    category_slug = request.GET.get('category', '').strip()
    employment_type = request.GET.get('employment_type', '').strip()
    work_mode = request.GET.get('work_mode', '').strip()
    experience_level = request.GET.get('experience_level', '').strip()
    salary_min_raw = request.GET.get('salary_min', '').strip()
    salary_max_raw = request.GET.get('salary_max', '').strip()
    sort_by = request.GET.get('sort', 'newest').strip()

    jobs_qs = Job.objects.published_eligible().select_related('company', 'category')

    if query:
        jobs_qs = jobs_qs.filter(
            Q(title__icontains=query)
            | Q(required_skills__icontains=query)
            | Q(description__icontains=query)
            | Q(responsibilities__icontains=query)
            | Q(qualifications__icontains=query)
            | Q(company__name__icontains=query)
            | Q(location__icontains=query)
        )

    if location:
        if 'remote' in location.lower():
            jobs_qs = jobs_qs.filter(
                Q(work_mode=Job.WorkMode.REMOTE)
                | Q(is_remote=True)
                | Q(location__icontains=location)
            )
        else:
            jobs_qs = jobs_qs.filter(location__icontains=location)

    active_category = None
    if category_slug:
        active_category = JobCategory.objects.filter(slug=category_slug).first()
        jobs_qs = jobs_qs.filter(category__slug=category_slug)

    valid_employment_types = {choice[0] for choice in Job.EmploymentType.choices}
    if employment_type in valid_employment_types:
        jobs_qs = jobs_qs.filter(employment_type=employment_type)
    else:
        employment_type = ''

    valid_work_modes = {choice[0] for choice in Job.WorkMode.choices}
    if work_mode in valid_work_modes:
        jobs_qs = jobs_qs.filter(work_mode=work_mode)
    else:
        work_mode = ''

    valid_experience_levels = {choice[0] for choice in Job.ExperienceLevel.choices}
    if experience_level in valid_experience_levels:
        jobs_qs = jobs_qs.filter(experience_level=experience_level)
    else:
        experience_level = ''

    salary_min_val = None
    if salary_min_raw:
        try:
            parsed = int(salary_min_raw)
            if parsed >= 0:
                salary_min_val = parsed
                jobs_qs = jobs_qs.filter(
                    Q(salary_max__gte=parsed) | Q(salary_min__gte=parsed)
                )
        except ValueError:
            salary_min_raw = ''

    salary_max_val = None
    if salary_max_raw:
        try:
            parsed = int(salary_max_raw)
            if parsed >= 0:
                salary_max_val = parsed
                jobs_qs = jobs_qs.filter(
                    Q(salary_min__lte=parsed) | Q(salary_max__lte=parsed)
                )
        except ValueError:
            salary_max_raw = ''

    if sort_by == 'oldest':
        jobs_qs = jobs_qs.order_by('created_at')
    elif sort_by == 'salary_high':
        jobs_qs = jobs_qs.order_by(
            F('salary_max').desc(nulls_last=True),
            F('salary_min').desc(nulls_last=True),
            '-created_at',
        )
    elif sort_by == 'title':
        jobs_qs = jobs_qs.order_by('title', '-created_at')
    else:
        sort_by = 'newest'
        jobs_qs = jobs_qs.order_by('-created_at')

    paginator = Paginator(jobs_qs, 9)
    page_obj = paginator.get_page(request.GET.get('page'))

    query_params = request.GET.copy()
    query_params.pop('page', None)
    pagination_query = query_params.urlencode()

    categories = JobCategory.objects.order_by('display_order', 'name')

    return render(
        request,
        'jobs/job_list.html',
        {
            'jobs': page_obj.object_list,
            'page_obj': page_obj,
            'total_results': paginator.count,
            'pagination_query': pagination_query,
            'categories': categories,
            'employment_types': Job.EmploymentType.choices,
            'work_modes': Job.WorkMode.choices,
            'experience_levels': Job.ExperienceLevel.choices,
            'query': query,
            'location': location,
            'selected_category': category_slug,
            'selected_employment_type': employment_type,
            'selected_work_mode': work_mode,
            'selected_experience_level': experience_level,
            'salary_min': salary_min_raw if salary_min_val is not None else '',
            'salary_max': salary_max_raw if salary_max_val is not None else '',
            'sort_by': sort_by,
            'active_category': active_category,
            'has_filters': bool(
                query
                or location
                or category_slug
                or employment_type
                or work_mode
                or experience_level
                or salary_min_val is not None
                or salary_max_val is not None
            ),
        },
    )


def _render_job_detail(request, job):
    is_candidate = False
    existing_application = None
    is_saved = False
    has_reported = False
    can_report = False
    report_form = None
    allow_job_reporting = PlatformSettings.get_solo().allow_job_reporting

    if request.user.is_authenticated:
        profile = getattr(request.user, 'profile', None)
        is_candidate = profile is not None and profile.role == UserProfile.Role.CANDIDATE
        if is_candidate:
            existing_application = JobApplication.objects.filter(
                job=job,
                applicant=request.user,
            ).first()
            is_saved = SavedJob.objects.filter(user=request.user, job=job).exists()

        is_owner = job.company.owner_id == request.user.pk
        if allow_job_reporting and not is_owner:
            can_report = True
            has_reported = JobReport.objects.filter(job=job, reporter=request.user).exists()
            if not has_reported:
                report_form = JobReportForm()

    return render(
        request,
        'jobs/job_detail.html',
        {
            'job': job,
            'is_candidate': is_candidate,
            'existing_application': existing_application,
            'is_saved': is_saved,
            'allow_job_reporting': allow_job_reporting,
            'can_report': can_report,
            'has_reported': has_reported,
            'report_form': report_form,
        },
    )


def job_detail(request, slug):
    """Display full details for a published, non-expired job posting by slug."""
    job = get_object_or_404(
        Job.objects.published_eligible().select_related('company', 'category'),
        slug=slug,
    )
    return _render_job_detail(request, job)


def job_detail_by_id(request, pk):
    """Display full details for a published, non-expired job posting by numeric ID."""
    job = get_object_or_404(
        Job.objects.published_eligible().select_related('company', 'category'),
        pk=pk,
    )
    return _render_job_detail(request, job)


@candidate_required
def job_apply_by_id(request, pk):
    """Render or submit an application for a job via /jobs/<job_id>/apply/."""
    job = get_object_or_404(Job.objects.select_related('company', 'category'), pk=pk)
    return handle_candidate_job_application(request, job, allow_get=True)


@login_required
@require_POST
def job_report_view(request, pk):
    """Allow an authenticated user to report a suspicious or inappropriate job once."""
    job = get_object_or_404(Job.objects.select_related('company'), pk=pk)
    if not PlatformSettings.get_solo().allow_job_reporting:
        messages.error(request, 'Job reporting is currently disabled by administrators.')
        return redirect(job.get_absolute_url() if job.is_open_for_applications else 'jobs:list')

    if job.company.owner_id == request.user.pk:
        messages.error(request, 'You cannot report a job belonging to your own company.')
        return redirect('jobs:list')

    if JobReport.objects.filter(job=job, reporter=request.user).exists():
        messages.info(request, 'You have already submitted a report for this job posting.')
        return redirect(job.get_absolute_url() if job.is_open_for_applications else 'jobs:list')

    form = JobReportForm(request.POST)
    if form.is_valid():
        try:
            report = form.save(commit=False)
            report.job = job
            report.reporter = request.user
            report.save()
        except IntegrityError:
            messages.info(request, 'You have already submitted a report for this job posting.')
        else:
            notify_admins(
                title=f'New Job Report: {job.title}',
                message=f'{request.user.username} reported "{job.title}" ({report.get_reason_display()}).',
                notification_type=CandidateNotification.NotificationType.JOB_REPORT,
                category=CandidateNotification.Category.REPORT,
                related_job=job,
                related_company=job.company,
                action_url=reverse('admin_dashboard:report_detail', args=[report.pk]),
            )
            messages.success(
                request,
                'Thank you. Your report has been submitted for administrator review.',
            )
    else:
        err = '; '.join(
            msg for field_errors in form.errors.values() for msg in field_errors
        )
        messages.error(request, err or 'Please provide valid details for your report.')

    if job.is_open_for_applications:
        return redirect(job.get_absolute_url())
    return redirect('jobs:list')
