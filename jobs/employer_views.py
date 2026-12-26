import os

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.candidate_utils import get_or_create_candidate_profile
from accounts.models import CandidateNotification
from communications.services import notify_admins
from companies.utils import employer_required, get_employer_dashboard_context, get_owned_company
from dashboard_admin.models import PlatformSettings
from .forms import EmployerJobForm
from .models import Job, JobApplication
from .services import transition_application_status


def _job_requires_admin_approval(company):
    settings_obj = PlatformSettings.get_solo()
    if settings_obj.require_job_approval:
        return True
    if settings_obj.require_verified_company_to_publish and not company.is_verified:
        return True
    return False


def _require_owned_company_or_redirect(request):
    company = get_owned_company(request.user)
    if company is None:
        messages.info(request, 'Please register your company profile before managing job postings.')
        return None
    return company


@employer_required
def employer_jobs_list_view(request):
    """Display, search, and filter jobs belonging solely to the employer's company."""
    company = get_owned_company(request.user)
    query = request.GET.get('q', '').strip()
    selected_status = request.GET.get('status', '').strip()

    if company is not None:
        Job.close_expired_for_company(company)
        jobs_qs = (
            company.jobs.select_related('category')
            .annotate(applications_count=Count('applications'))
            .order_by('-created_at')
        )
        if query:
            jobs_qs = jobs_qs.filter(title__icontains=query)

        valid_statuses = {choice[0] for choice in Job.Status.choices}
        if selected_status in valid_statuses:
            jobs_qs = jobs_qs.filter(status=selected_status)
        else:
            selected_status = ''
    else:
        jobs_qs = Job.objects.none()
        selected_status = ''

    return render(
        request,
        'employer/jobs.html',
        get_employer_dashboard_context(
            request,
            'jobs',
            {
                'jobs': jobs_qs,
                'query': query,
                'selected_status': selected_status,
                'status_choices': Job.Status.choices,
                'has_filters': bool(query or selected_status),
            },
        ),
    )


@employer_required
def employer_job_create_view(request):
    """Create a new job posting strictly linked to the employer's own company."""
    company = _require_owned_company_or_redirect(request)
    if company is None:
        return redirect('employer_company:register')

    if request.method == 'POST':
        form = EmployerJobForm(request.POST)
        if form.is_valid():
            job = form.save(commit=False)
            job.company = company
            needs_approval = (
                job.status == Job.Status.PUBLISHED and _job_requires_admin_approval(company)
            )
            if needs_approval:
                job.moderation_status = Job.ModerationStatus.PENDING
            else:
                job.moderation_status = Job.ModerationStatus.APPROVED
            job.save()
            if needs_approval:
                notify_admins(
                    title=f'Job Awaiting Approval: {job.title}',
                    message=f'{company.name} submitted "{job.title}" for moderation review.',
                    notification_type=CandidateNotification.NotificationType.JOB_MODERATION,
                    category=CandidateNotification.Category.MODERATION,
                    related_job=job,
                    related_company=company,
                    action_url=reverse('admin_dashboard:job_detail', args=[job.pk]),
                )
                messages.info(
                    request,
                    f'Job "{job.title}" has been submitted for administrator approval before going live.',
                )
            else:
                messages.success(request, f'Job "{job.title}" has been created ({job.get_status_display()}).')
            return redirect('employer:jobs')
    else:
        form = EmployerJobForm()

    return render(
        request,
        'employer/job_form.html',
        get_employer_dashboard_context(
            request,
            'jobs',
            {
                'form': form,
                'is_edit': False,
                'job': None,
            },
        ),
    )


@employer_required
def employer_job_edit_view(request, pk):
    """Edit an existing job owned by the authenticated employer's company."""
    company = _require_owned_company_or_redirect(request)
    if company is None:
        return redirect('employer_company:register')

    job = get_object_or_404(Job, pk=pk, company=company)
    prior_moderation = job.moderation_status
    if request.method == 'POST':
        form = EmployerJobForm(request.POST, instance=job)
        if form.is_valid():
            updated_job = form.save(commit=False)
            re_submitted = False
            if prior_moderation in (
                Job.ModerationStatus.REJECTED,
                Job.ModerationStatus.REQUIRES_CORRECTION,
            ) or (
                updated_job.status == Job.Status.PUBLISHED
                and _job_requires_admin_approval(company)
            ):
                updated_job.moderation_status = Job.ModerationStatus.PENDING
                re_submitted = True
            updated_job.save()
            if re_submitted:
                notify_admins(
                    title=f'Job Resubmitted for Review: {updated_job.title}',
                    message=f'{company.name} updated "{updated_job.title}" and requested approval.',
                    notification_type=CandidateNotification.NotificationType.JOB_MODERATION,
                    category=CandidateNotification.Category.MODERATION,
                    related_job=updated_job,
                    related_company=company,
                    action_url=reverse('admin_dashboard:job_detail', args=[updated_job.pk]),
                )
                messages.info(
                    request,
                    f'Job "{updated_job.title}" has been updated and queued for administrator approval.',
                )
            else:
                messages.success(request, f'Job "{updated_job.title}" has been updated.')
            return redirect('employer:jobs')
    else:
        form = EmployerJobForm(instance=job)

    return render(
        request,
        'employer/job_form.html',
        get_employer_dashboard_context(
            request,
            'jobs',
            {
                'form': form,
                'is_edit': True,
                'job': job,
            },
        ),
    )


@employer_required
def employer_job_delete_view(request, pk):
    """Confirm and delete a job owned by the authenticated employer's company."""
    company = _require_owned_company_or_redirect(request)
    if company is None:
        return redirect('employer_company:register')

    job = get_object_or_404(Job, pk=pk, company=company)
    if request.method == 'POST':
        title = job.title
        job.delete()
        messages.success(request, f'Job "{title}" has been deleted.')
        return redirect('employer:jobs')

    return render(
        request,
        'employer/job_confirm_delete.html',
        get_employer_dashboard_context(
            request,
            'jobs',
            {
                'job': job,
                'applications_count': job.applications.count(),
            },
        ),
    )


@employer_required
@require_POST
def employer_job_status_view(request, pk):
    """Activate (publish), deactivate, or close a job owned by the employer's company."""
    company = _require_owned_company_or_redirect(request)
    if company is None:
        return redirect('employer_company:register')

    job = get_object_or_404(Job, pk=pk, company=company)
    target_status = request.POST.get('status', '').strip()
    valid_statuses = {choice[0] for choice in Job.Status.choices}

    if target_status not in valid_statuses:
        messages.error(request, 'Invalid job status requested.')
        return redirect('employer:jobs')

    if target_status == Job.Status.PUBLISHED and job.is_expired:
        messages.error(
            request,
            f'Cannot publish "{job.title}" because its application deadline ({job.application_deadline}) has passed. Update the deadline first.',
        )
        return redirect('employer:jobs')

    job.status = target_status
    if target_status == Job.Status.PUBLISHED and (
        job.moderation_status in (Job.ModerationStatus.REJECTED, Job.ModerationStatus.REQUIRES_CORRECTION)
        or (
            _job_requires_admin_approval(company)
            and job.moderation_status != Job.ModerationStatus.APPROVED
        )
    ):
        job.moderation_status = Job.ModerationStatus.PENDING
        job.save()
        notify_admins(
            title=f'Job Submitted for Approval: {job.title}',
            message=f'{company.name} submitted "{job.title}" for publishing approval.',
            notification_type=CandidateNotification.NotificationType.JOB_MODERATION,
            category=CandidateNotification.Category.MODERATION,
            related_job=job,
            related_company=company,
            action_url=reverse('admin_dashboard:job_detail', args=[job.pk]),
        )
        messages.info(request, f'"{job.title}" has been submitted for administrator approval.')
        return redirect('employer:jobs')

    job.save()
    messages.success(request, f'"{job.title}" status updated to {job.get_status_display()}.')
    return redirect('employer:jobs')


def _employer_application_detail_context(request, application):
    candidate_profile = get_or_create_candidate_profile(application.applicant)
    allowed_set = application.allowed_employer_transitions()
    action_specs = [
        (JobApplication.Status.REVIEWING, 'Mark Under Review', 'btn-tl-outline', 'bi-hourglass-split'),
        (JobApplication.Status.SHORTLISTED, 'Shortlist Candidate', 'btn-tl-primary', 'bi-star'),
        (JobApplication.Status.ACCEPTED, 'Accept Application', 'btn-success text-white', 'bi-check2-circle'),
        (JobApplication.Status.REJECTED, 'Reject Application', 'btn-outline-danger', 'bi-x-circle'),
    ]
    available_actions = [
        {
            'status': status_val,
            'label': label,
            'btn_class': btn_class,
            'icon': icon,
        }
        for status_val, label, btn_class, icon in action_specs
        if status_val in allowed_set
    ]
    return get_employer_dashboard_context(
        request,
        'applications',
        {
            'application': application,
            'applicant_profile': getattr(application.applicant, 'profile', None),
            'applicant_candidate_profile': candidate_profile,
            'applicant_skills': application.applicant.skills.all(),
            'applicant_educations': application.applicant.educations.all(),
            'applicant_experiences': application.applicant.experiences.all(),
            'status_history': application.status_history.select_related('changed_by').all(),
            'available_actions': available_actions,
        },
    )


@employer_required
def employer_applications_list_view(request):
    """List, search, filter, sort, and paginate applications for the employer's own company."""
    company = get_owned_company(request.user)
    query = request.GET.get('q', '').strip()
    selected_job_raw = request.GET.get('job', '').strip()
    selected_status = request.GET.get('status', '').strip()
    sort_by = request.GET.get('sort', 'newest').strip()

    selected_job_id = None
    company_jobs = Job.objects.none()

    if company is not None:
        company_jobs = company.jobs.order_by('title')
        apps_qs = (
            JobApplication.objects.filter(job__company=company)
            .select_related('job', 'applicant', 'applicant__candidate_profile')
        )
        if query:
            apps_qs = apps_qs.filter(
                Q(applicant__first_name__icontains=query)
                | Q(applicant__last_name__icontains=query)
                | Q(applicant__username__icontains=query)
                | Q(applicant__email__icontains=query)
                | Q(applicant__candidate_profile__headline__icontains=query)
                | Q(job__title__icontains=query)
            )
        if selected_job_raw:
            try:
                parsed_job = int(selected_job_raw)
                if company_jobs.filter(pk=parsed_job).exists():
                    selected_job_id = parsed_job
                    apps_qs = apps_qs.filter(job_id=parsed_job)
            except ValueError:
                pass

        valid_statuses = {choice[0] for choice in JobApplication.Status.choices}
        if selected_status in valid_statuses:
            apps_qs = apps_qs.filter(status=selected_status)
        else:
            selected_status = ''

        if sort_by == 'oldest':
            apps_qs = apps_qs.order_by('created_at')
        else:
            sort_by = 'newest'
            apps_qs = apps_qs.order_by('-created_at')
    else:
        apps_qs = JobApplication.objects.none()
        selected_status = ''
        sort_by = 'newest'

    paginator = Paginator(apps_qs, 10)
    page_obj = paginator.get_page(request.GET.get('page'))
    query_params = request.GET.copy()
    query_params.pop('page', None)

    return render(
        request,
        'employer/applications.html',
        get_employer_dashboard_context(
            request,
            'applications',
            {
                'page_obj': page_obj,
                'applications': page_obj.object_list,
                'total_results': paginator.count,
                'pagination_query': query_params.urlencode(),
                'company_jobs': company_jobs,
                'status_choices': JobApplication.Status.choices,
                'query': query,
                'selected_job_id': selected_job_id,
                'selected_status': selected_status,
                'sort_by': sort_by,
                'has_filters': bool(query or selected_job_id or selected_status),
            },
        ),
    )


@employer_required
def employer_application_detail_view(request, pk):
    """Display full applicant profile, resume link, cover letter, and status timeline."""
    company = _require_owned_company_or_redirect(request)
    if company is None:
        return redirect('employer_company:register')

    application = get_object_or_404(
        JobApplication.objects.select_related(
            'job',
            'job__company',
            'applicant',
            'applicant__profile',
            'applicant__candidate_profile',
        ),
        pk=pk,
        job__company=company,
    )
    return render(
        request,
        'employer/application_detail.html',
        _employer_application_detail_context(request, application),
    )


@employer_required
@require_POST
def employer_application_status_view(request, pk):
    """Update an application status atomically after verifying company ownership and transitions."""
    company = _require_owned_company_or_redirect(request)
    if company is None:
        return redirect('employer_company:register')

    application = get_object_or_404(
        JobApplication.objects.select_related(
            'job',
            'job__company',
            'applicant',
            'applicant__profile',
            'applicant__candidate_profile',
        ),
        pk=pk,
        job__company=company,
    )
    target_status = (request.POST.get('status') or '').strip()
    note = (request.POST.get('note') or '').strip()

    try:
        updated = transition_application_status(
            application=application,
            new_status=target_status,
            actor=request.user,
            note=note,
            is_withdrawal=False,
        )
    except ValidationError as exc:
        messages.error(request, exc.messages[0] if exc.messages else 'Invalid status transition.')
        return render(
            request,
            'employer/application_detail.html',
            _employer_application_detail_context(request, application),
            status=400,
        )

    messages.success(
        request,
        f'Application status updated to "{updated.get_status_display()}".',
    )
    return redirect('employer:application_detail', pk=updated.pk)


@employer_required
def employer_application_resume_view(request, pk):
    """Serve the application-time PDF resume strictly to the owning company's employer."""
    company = _require_owned_company_or_redirect(request)
    if company is None:
        raise Http404('Company profile required.')

    application = get_object_or_404(JobApplication, pk=pk, job__company=company)
    if not application.resume or not application.resume.name:
        raise Http404('No resume attached to this application.')

    storage = application.resume.storage
    if not storage.exists(application.resume.name):
        raise Http404('Submitted resume file could not be found.')

    filename = application.resume_original_name or os.path.basename(application.resume.name)
    download = request.GET.get('download') == '1'
    response = FileResponse(
        application.resume.open('rb'),
        content_type='application/pdf',
        as_attachment=download,
        filename=filename,
    )
    response['X-Content-Type-Options'] = 'nosniff'
    return response
