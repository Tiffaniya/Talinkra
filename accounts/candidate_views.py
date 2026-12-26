import os

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import F, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from communications.models import DirectMessage
from jobs.models import Job, JobApplication, JobCategory, SavedJob
from jobs.services import submit_job_application, transition_application_status
from .candidate_forms import (
    CandidateEducationForm,
    CandidateExperienceForm,
    CandidateProfileForm,
    CandidateResumeForm,
    CandidateSkillForm,
    JobApplicationForm,
)
from .candidate_utils import (
    candidate_required,
    delete_stored_file,
    get_or_create_candidate_profile,
    get_recommended_jobs_for_candidate,
    safe_original_filename,
)
from .models import (
    CandidateEducation,
    CandidateExperience,
    CandidateNotification,
    CandidateSkill,
)


def _safe_next_url(request, fallback_url_name='candidate:dashboard'):
    """Return a safe same-origin redirect target or fall back to a named candidate route."""
    next_url = request.POST.get('next') or request.GET.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return reverse(fallback_url_name)


def _dashboard_context(request, active_nav, extra=None):
    """Build shared sidebar and topbar context backed by live database counts."""
    user = request.user
    candidate_profile = get_or_create_candidate_profile(user)
    display_name = user.get_full_name().strip() or user.username
    name_parts = [part[0] for part in display_name.split() if part]
    initials = ''.join(name_parts[:2]).upper() or 'CA'

    notifications_qs = CandidateNotification.objects.filter(user=user)
    unread_messages_count = DirectMessage.objects.filter(receiver=user, is_read=False).count()
    context = {
        'active_nav': active_nav,
        'user_profile': getattr(user, 'profile', None),
        'candidate_profile': candidate_profile,
        'candidate_display_name': display_name,
        'candidate_initials': initials,
        'unread_messages_count': unread_messages_count,
        'unread_notifications_count': notifications_qs.filter(is_read=False).count(),
        'topbar_notifications': notifications_qs.select_related('related_job', 'related_application', 'related_company')[:5],
        'nav_saved_count': SavedJob.objects.filter(user=user).count(),
        'nav_applications_count': JobApplication.objects.filter(applicant=user).count(),
    }
    if extra:
        context.update(extra)
    return context


@candidate_required
def dashboard_overview_view(request):
    """Candidate Dashboard overview with real profile completion, KPIs, and activity."""
    user = request.user
    candidate_profile = get_or_create_candidate_profile(user)
    completion = candidate_profile.get_completion_data()

    applications_qs = (
        JobApplication.objects.filter(applicant=user)
        .select_related('job', 'job__company', 'job__category')
        .order_by('-created_at')
    )
    total_applications_count = applications_qs.count()
    under_review_count = applications_qs.filter(
        status__in=[JobApplication.Status.REVIEWING, JobApplication.Status.SHORTLISTED]
    ).count()
    interview_count = applications_qs.filter(status=JobApplication.Status.INTERVIEW).count()
    saved_jobs_count = SavedJob.objects.filter(user=user).count()

    recommended_jobs, has_skill_matches = get_recommended_jobs_for_candidate(user, limit=4)
    saved_job_ids = set(SavedJob.objects.filter(user=user).values_list('job_id', flat=True))
    recent_notifications = (
        CandidateNotification.objects.filter(user=user)
        .select_related('related_job', 'related_application')[:5]
    )

    return render(
        request,
        'candidate/overview.html',
        _dashboard_context(
            request,
            'overview',
            {
                'completion': completion,
                'total_applications_count': total_applications_count,
                'saved_jobs_count': saved_jobs_count,
                'under_review_count': under_review_count,
                'interview_count': interview_count,
                'recent_applications': applications_qs[:5],
                'recommended_jobs': recommended_jobs,
                'has_skill_matches': has_skill_matches,
                'has_candidate_skills': user.skills.exists(),
                'saved_job_ids': saved_job_ids,
                'recent_notifications': recent_notifications,
            },
        ),
    )


@candidate_required
def profile_view(request):
    """View and update the logged-in candidate's own profile and photo."""
    user = request.user
    user_profile = user.profile
    candidate_profile = get_or_create_candidate_profile(user)

    if request.method == 'POST':
        form = CandidateProfileForm(request.POST, request.FILES, user=user)
        if form.is_valid():
            full_name = form.cleaned_data['full_name']
            parts = full_name.split(None, 1)
            user.first_name = parts[0][:150]
            user.last_name = parts[1][:150] if len(parts) > 1 else ''
            user.email = form.cleaned_data['email']
            user.save(update_fields=['first_name', 'last_name', 'email'])

            user_profile.phone_number = form.cleaned_data['phone_number']
            user_profile.save(update_fields=['phone_number'])

            candidate_profile.headline = form.cleaned_data['headline']
            candidate_profile.location = form.cleaned_data['location']
            candidate_profile.about = form.cleaned_data['about']
            candidate_profile.linkedin_url = form.cleaned_data['linkedin_url']
            candidate_profile.portfolio_url = form.cleaned_data['portfolio_url']
            candidate_profile.github_url = form.cleaned_data['github_url']

            new_photo = form.cleaned_data.get('profile_photo')
            if new_photo:
                old_photo = candidate_profile.profile_photo
                if old_photo and old_photo.name:
                    old_photo_name = old_photo.name
                    old_storage = old_photo.storage
                else:
                    old_photo_name = None
                    old_storage = None
                candidate_profile.profile_photo = new_photo
                candidate_profile.save()
                if old_photo_name and old_storage and old_storage.exists(old_photo_name):
                    old_storage.delete(old_photo_name)
            else:
                candidate_profile.save()

            messages.success(request, 'Your candidate profile has been updated.')
            return redirect('candidate:profile')
    else:
        form = CandidateProfileForm(
            user=user,
            initial={
                'full_name': user.get_full_name().strip() or user.username,
                'email': user.email,
                'phone_number': user_profile.phone_number,
                'headline': candidate_profile.headline,
                'location': candidate_profile.location,
                'about': candidate_profile.about,
                'linkedin_url': candidate_profile.linkedin_url,
                'portfolio_url': candidate_profile.portfolio_url,
                'github_url': candidate_profile.github_url,
            },
        )

    return render(
        request,
        'candidate/profile.html',
        _dashboard_context(
            request,
            'profile',
            {
                'form': form,
                'completion': candidate_profile.get_completion_data(),
                'skills': user.skills.all(),
                'educations': user.educations.all(),
                'experiences': user.experiences.all(),
            },
        ),
    )


@candidate_required
@require_POST
def profile_remove_photo_view(request):
    """Remove the logged-in candidate's profile photo securely."""
    candidate_profile = get_or_create_candidate_profile(request.user)
    if candidate_profile.profile_photo:
        delete_stored_file(candidate_profile.profile_photo)
        candidate_profile.profile_photo = None
        candidate_profile.save(update_fields=['profile_photo', 'updated_at'])
        messages.success(request, 'Your profile photo has been removed.')
    return redirect('candidate:profile')


@candidate_required
def resume_view(request):
    """Upload, replace, inspect, and manage the candidate's PDF resume."""
    candidate_profile = get_or_create_candidate_profile(request.user)

    if request.method == 'POST':
        form = CandidateResumeForm(request.POST, request.FILES)
        if form.is_valid():
            uploaded = form.cleaned_data['resume']
            old_name = candidate_profile.resume.name if candidate_profile.has_resume else None
            old_storage = candidate_profile.resume.storage if candidate_profile.has_resume else None

            candidate_profile.resume = uploaded
            candidate_profile.resume_original_name = safe_original_filename(uploaded)
            candidate_profile.resume_uploaded_at = timezone.now()
            candidate_profile.resume_size = uploaded.size
            candidate_profile.save()

            if old_name and old_storage and old_storage.exists(old_name):
                old_storage.delete(old_name)

            messages.success(request, 'Your PDF resume has been uploaded securely.')
            return redirect('candidate:resume')
    else:
        form = CandidateResumeForm()

    return render(
        request,
        'candidate/resume.html',
        _dashboard_context(
            request,
            'resume',
            {
                'form': form,
            },
        ),
    )


@candidate_required
def resume_file_view(request, download=False):
    """Serve the logged-in candidate's private PDF resume after strict ownership checks."""
    candidate_profile = get_or_create_candidate_profile(request.user)
    if not candidate_profile.has_resume:
        raise Http404('No resume uploaded.')

    storage = candidate_profile.resume.storage
    if not storage.exists(candidate_profile.resume.name):
        raise Http404('Resume file could not be found.')

    filename = candidate_profile.resume_original_name or 'resume.pdf'
    file_handle = candidate_profile.resume.open('rb')
    response = FileResponse(
        file_handle,
        content_type='application/pdf',
        as_attachment=download,
        filename=filename,
    )
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@candidate_required
@require_POST
def resume_delete_view(request):
    """Delete the logged-in candidate's stored PDF resume."""
    candidate_profile = get_or_create_candidate_profile(request.user)
    if candidate_profile.has_resume:
        delete_stored_file(candidate_profile.resume)
        candidate_profile.resume = None
        candidate_profile.resume_original_name = ''
        candidate_profile.resume_uploaded_at = None
        candidate_profile.resume_size = None
        candidate_profile.save()
        messages.success(request, 'Your resume has been removed.')
    return redirect('candidate:resume')


@candidate_required
def skills_education_view(request):
    """Manage candidate skills and academic education records."""
    user = request.user
    skill_form = CandidateSkillForm(user=user)
    education_form = CandidateEducationForm()

    if request.method == 'POST':
        action = request.POST.get('action', '')
        if action == 'add_skill':
            skill_form = CandidateSkillForm(request.POST, user=user)
            if skill_form.is_valid():
                skill = skill_form.save(commit=False)
                skill.user = user
                skill.save()
                messages.success(request, f'Skill "{skill.name}" added to your profile.')
                return redirect('candidate:skills')
        elif action == 'add_education':
            education_form = CandidateEducationForm(request.POST)
            if education_form.is_valid():
                education = education_form.save(commit=False)
                education.user = user
                education.save()
                messages.success(request, 'Education record added to your profile.')
                return redirect('candidate:skills')

    return render(
        request,
        'candidate/skills_education.html',
        _dashboard_context(
            request,
            'skills',
            {
                'skill_form': skill_form,
                'education_form': education_form,
                'skills': user.skills.all(),
                'educations': user.educations.all(),
            },
        ),
    )


@candidate_required
def skill_edit_view(request, pk):
    """Edit an existing skill owned by the logged-in candidate."""
    skill = get_object_or_404(CandidateSkill, pk=pk, user=request.user)
    if request.method == 'POST':
        form = CandidateSkillForm(request.POST, instance=skill, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, f'Skill "{skill.name}" updated.')
            return redirect('candidate:skills')
    else:
        form = CandidateSkillForm(instance=skill, user=request.user)

    return render(
        request,
        'candidate/edit_item.html',
        _dashboard_context(
            request,
            'skills',
            {
                'page_title': 'Edit Skill',
                'back_url': reverse('candidate:skills'),
                'form': form,
                'submit_label': 'Save Skill',
            },
        ),
    )


@candidate_required
@require_POST
def skill_delete_view(request, pk):
    """Delete a skill owned by the logged-in candidate."""
    skill = get_object_or_404(CandidateSkill, pk=pk, user=request.user)
    name = skill.name
    skill.delete()
    messages.success(request, f'Removed skill "{name}".')
    return redirect('candidate:skills')


@candidate_required
def education_edit_view(request, pk):
    """Edit an education record owned by the logged-in candidate."""
    education = get_object_or_404(CandidateEducation, pk=pk, user=request.user)
    if request.method == 'POST':
        form = CandidateEducationForm(request.POST, instance=education)
        if form.is_valid():
            form.save()
            messages.success(request, 'Education record updated.')
            return redirect('candidate:skills')
    else:
        form = CandidateEducationForm(instance=education)

    return render(
        request,
        'candidate/edit_item.html',
        _dashboard_context(
            request,
            'skills',
            {
                'page_title': 'Edit Education Record',
                'back_url': reverse('candidate:skills'),
                'form': form,
                'submit_label': 'Save Education',
            },
        ),
    )


@candidate_required
@require_POST
def education_delete_view(request, pk):
    """Delete an education record owned by the logged-in candidate."""
    education = get_object_or_404(CandidateEducation, pk=pk, user=request.user)
    education.delete()
    messages.success(request, 'Education record removed.')
    return redirect('candidate:skills')


@candidate_required
def experience_view(request):
    """List and add candidate work experience records."""
    user = request.user
    if request.method == 'POST':
        form = CandidateExperienceForm(request.POST)
        if form.is_valid():
            exp = form.save(commit=False)
            exp.user = user
            exp.save()
            messages.success(request, f'Added experience "{exp.job_title}" at {exp.company_name}.')
            return redirect('candidate:experience')
    else:
        form = CandidateExperienceForm()

    return render(
        request,
        'candidate/experience.html',
        _dashboard_context(
            request,
            'experience',
            {
                'form': form,
                'experiences': user.experiences.all(),
            },
        ),
    )


@candidate_required
def experience_edit_view(request, pk):
    """Edit an existing work experience record owned by the logged-in candidate."""
    exp = get_object_or_404(CandidateExperience, pk=pk, user=request.user)
    if request.method == 'POST':
        form = CandidateExperienceForm(request.POST, instance=exp)
        if form.is_valid():
            form.save()
            messages.success(request, 'Work experience updated.')
            return redirect('candidate:experience')
    else:
        form = CandidateExperienceForm(instance=exp)

    return render(
        request,
        'candidate/edit_item.html',
        _dashboard_context(
            request,
            'experience',
            {
                'page_title': 'Edit Work Experience',
                'back_url': reverse('candidate:experience'),
                'form': form,
                'submit_label': 'Save Experience',
            },
        ),
    )


@candidate_required
@require_POST
def experience_delete_view(request, pk):
    """Delete a work experience record owned by the logged-in candidate."""
    exp = get_object_or_404(CandidateExperience, pk=pk, user=request.user)
    exp.delete()
    messages.success(request, 'Work experience removed.')
    return redirect('candidate:experience')


@candidate_required
def job_search_view(request):
    """Search, filter, sort, and paginate active jobs inside the candidate dashboard."""
    query = request.GET.get('q', '').strip()
    location = request.GET.get('location', '').strip()
    category_slug = request.GET.get('category', '').strip()
    employment_type = request.GET.get('employment_type', '').strip()
    experience_level = request.GET.get('experience_level', '').strip()
    salary_min_raw = request.GET.get('salary_min', '').strip()
    sort_by = request.GET.get('sort', 'newest').strip()

    jobs_qs = Job.objects.published_eligible().select_related('company', 'category')

    if query:
        jobs_qs = jobs_qs.filter(
            Q(title__icontains=query)
            | Q(required_skills__icontains=query)
            | Q(description__icontains=query)
            | Q(company__name__icontains=query)
        )

    if location:
        if 'remote' in location.lower():
            jobs_qs = jobs_qs.filter(Q(is_remote=True) | Q(location__icontains=location))
        else:
            jobs_qs = jobs_qs.filter(location__icontains=location)

    if category_slug:
        jobs_qs = jobs_qs.filter(category__slug=category_slug)

    valid_employment_types = {choice[0] for choice in Job.EmploymentType.choices}
    if employment_type in valid_employment_types:
        jobs_qs = jobs_qs.filter(employment_type=employment_type)
    else:
        employment_type = ''

    valid_experience_levels = {choice[0] for choice in Job.ExperienceLevel.choices}
    if experience_level in valid_experience_levels:
        jobs_qs = jobs_qs.filter(experience_level=experience_level)
    else:
        experience_level = ''

    has_salary_data = Job.objects.published_eligible().filter(
        Q(salary_min__isnull=False) | Q(salary_max__isnull=False)
    ).exists()

    salary_min_val = None
    if salary_min_raw:
        try:
            parsed_salary = int(salary_min_raw)
            if parsed_salary >= 0:
                salary_min_val = parsed_salary
                jobs_qs = jobs_qs.filter(
                    Q(salary_max__gte=parsed_salary) | Q(salary_min__gte=parsed_salary)
                )
        except ValueError:
            salary_min_raw = ''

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

    saved_job_ids = set(SavedJob.objects.filter(user=request.user).values_list('job_id', flat=True))
    applied_job_ids = set(
        JobApplication.objects.filter(applicant=request.user).values_list('job_id', flat=True)
    )

    return render(
        request,
        'candidate/jobs.html',
        _dashboard_context(
            request,
            'jobs',
            {
                'page_obj': page_obj,
                'jobs': page_obj.object_list,
                'total_results': paginator.count,
                'categories': JobCategory.objects.order_by('display_order', 'name'),
                'employment_types': Job.EmploymentType.choices,
                'experience_levels': Job.ExperienceLevel.choices,
                'query': query,
                'location': location,
                'selected_category': category_slug,
                'selected_employment_type': employment_type,
                'selected_experience_level': experience_level,
                'salary_min': salary_min_raw if salary_min_val is not None else '',
                'has_salary_data': has_salary_data,
                'sort_by': sort_by,
                'has_filters': bool(
                    query
                    or location
                    or category_slug
                    or employment_type
                    or experience_level
                    or salary_min_val is not None
                ),
                'pagination_query': pagination_query,
                'saved_job_ids': saved_job_ids,
                'applied_job_ids': applied_job_ids,
            },
        ),
    )


@candidate_required
def candidate_job_detail_view(request, slug):
    """Display an active job posting inside the candidate workspace with save & apply controls."""
    job = get_object_or_404(
        Job.objects.published_eligible().select_related('company', 'category'),
        slug=slug,
    )
    candidate_profile = get_or_create_candidate_profile(request.user)
    existing_application = JobApplication.objects.filter(job=job, applicant=request.user).first()
    is_saved = SavedJob.objects.filter(user=request.user, job=job).exists()
    apply_form = JobApplicationForm(candidate_profile=candidate_profile)

    return render(
        request,
        'candidate/job_detail.html',
        _dashboard_context(
            request,
            'jobs',
            {
                'job': job,
                'existing_application': existing_application,
                'is_saved': is_saved,
                'apply_form': apply_form,
            },
        ),
    )


def handle_candidate_job_application(request, job, allow_get=False):
    """Shared application workflow used by both /jobs/<job_id>/apply/ and /candidate/jobs/<slug>/apply/."""
    candidate_profile = get_or_create_candidate_profile(request.user)

    if not job.is_open_for_applications:
        return render(
            request,
            'candidate/job_unavailable.html',
            _dashboard_context(
                request,
                'jobs',
                {
                    'job': job,
                    'reason': 'This job listing is closed, expired, or unpublished and is no longer accepting applications.',
                },
            ),
            status=400,
        )

    existing_application = JobApplication.objects.filter(job=job, applicant=request.user).first()
    if existing_application is not None:
        messages.info(request, f'You have already applied to {job.title} at {job.company.name}.')
        return redirect('candidate:application_detail', pk=existing_application.pk)

    is_saved = SavedJob.objects.filter(user=request.user, job=job).exists()

    if request.method == 'GET' and allow_get:
        form = JobApplicationForm(candidate_profile=candidate_profile)
        return render(
            request,
            'candidate/job_detail.html',
            _dashboard_context(
                request,
                'jobs',
                {
                    'job': job,
                    'existing_application': None,
                    'is_saved': is_saved,
                    'apply_form': form,
                },
            ),
        )

    form = JobApplicationForm(request.POST, request.FILES, candidate_profile=candidate_profile)
    if form.is_valid():
        try:
            application = submit_job_application(
                user=request.user,
                job=job,
                candidate_profile=candidate_profile,
                resume_choice=form.cleaned_data['resume_choice'],
                resume_file=form.cleaned_data.get('resume_file'),
                cover_letter=form.cleaned_data.get('cover_letter', ''),
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        except IntegrityError:
            existing = JobApplication.objects.filter(job=job, applicant=request.user).first()
            messages.info(request, 'You have already applied to this position.')
            if existing:
                return redirect('candidate:application_detail', pk=existing.pk)
            return redirect('candidate:applications')
        else:
            messages.success(
                request,
                f'Application submitted for {job.title} at {job.company.name}.',
            )
            return redirect('candidate:application_detail', pk=application.pk)

    return render(
        request,
        'candidate/job_detail.html',
        _dashboard_context(
            request,
            'jobs',
            {
                'job': job,
                'existing_application': None,
                'is_saved': is_saved,
                'apply_form': form,
            },
        ),
        status=400,
    )


@candidate_required
@require_POST
def apply_job_view(request, slug):
    """Submit a validated job application for an active job, preventing duplicates."""
    job = get_object_or_404(Job.objects.select_related('company', 'category'), slug=slug)
    return handle_candidate_job_application(request, job, allow_get=False)


@candidate_required
@require_POST
def toggle_save_job_view(request, slug):
    """Save or unsave a job for the logged-in candidate without duplicates."""
    job = get_object_or_404(Job, slug=slug)
    existing = SavedJob.objects.filter(user=request.user, job=job).first()

    if existing:
        existing.delete()
        messages.info(request, f'Removed "{job.title}" from your saved jobs.')
    else:
        if not job.is_open_for_applications:
            messages.error(request, 'Unpublished, expired, or closed jobs cannot be saved.')
            return redirect(_safe_next_url(request, 'candidate:jobs'))
        SavedJob.objects.get_or_create(user=request.user, job=job)
        messages.success(request, f'Saved "{job.title}" to your bookmarks.')

    return redirect(_safe_next_url(request, 'candidate:saved_jobs'))


@candidate_required
def saved_jobs_view(request):
    """Display the logged-in candidate's saved jobs with apply and remove controls."""
    saved_entries = (
        SavedJob.objects.filter(user=request.user)
        .select_related('job', 'job__company', 'job__category')
        .order_by('-created_at')
    )
    applied_job_ids = set(
        JobApplication.objects.filter(applicant=request.user).values_list('job_id', flat=True)
    )
    return render(
        request,
        'candidate/saved_jobs.html',
        _dashboard_context(
            request,
            'saved_jobs',
            {
                'saved_entries': saved_entries,
                'applied_job_ids': applied_job_ids,
            },
        ),
    )


@candidate_required
def applications_view(request):
    """List, search, filter, sort, and paginate the logged-in candidate's applications."""
    query = request.GET.get('q', '').strip()
    selected_status = request.GET.get('status', '').strip()
    sort_by = request.GET.get('sort', 'newest').strip()

    applications_qs = (
        JobApplication.objects.filter(applicant=request.user)
        .select_related('job', 'job__company', 'job__category')
    )
    if query:
        applications_qs = applications_qs.filter(
            Q(job__title__icontains=query) | Q(job__company__name__icontains=query)
        )

    valid_statuses = {choice[0] for choice in JobApplication.Status.choices}
    if selected_status in valid_statuses:
        applications_qs = applications_qs.filter(status=selected_status)
    else:
        selected_status = ''

    if sort_by == 'oldest':
        applications_qs = applications_qs.order_by('created_at')
    elif sort_by == 'updated':
        applications_qs = applications_qs.order_by('-updated_at', '-created_at')
    else:
        sort_by = 'newest'
        applications_qs = applications_qs.order_by('-created_at')

    paginator = Paginator(applications_qs, 10)
    page_obj = paginator.get_page(request.GET.get('page'))
    query_params = request.GET.copy()
    query_params.pop('page', None)

    return render(
        request,
        'candidate/applications.html',
        _dashboard_context(
            request,
            'applications',
            {
                'page_obj': page_obj,
                'applications': page_obj.object_list,
                'total_results': paginator.count,
                'pagination_query': query_params.urlencode(),
                'status_choices': JobApplication.Status.choices,
                'query': query,
                'selected_status': selected_status,
                'sort_by': sort_by,
                'has_filters': bool(query or selected_status),
            },
        ),
    )


@candidate_required
def application_detail_view(request, pk):
    """View details and status history of a single application owned by the logged-in candidate."""
    application = get_object_or_404(
        JobApplication.objects.select_related('job', 'job__company', 'job__category'),
        pk=pk,
        applicant=request.user,
    )
    return render(
        request,
        'candidate/application_detail.html',
        _dashboard_context(
            request,
            'applications',
            {
                'application': application,
                'status_history': application.status_history.select_related('changed_by').all(),
            },
        ),
    )


@candidate_required
def application_withdraw_view(request, pk):
    """Confirm and process candidate withdrawal when permitted by status rules."""
    application = get_object_or_404(
        JobApplication.objects.select_related('job', 'job__company'),
        pk=pk,
        applicant=request.user,
    )

    if request.method == 'POST':
        note = (request.POST.get('note') or '').strip()
        try:
            updated = transition_application_status(
                application=application,
                new_status=JobApplication.Status.WITHDRAWN,
                actor=request.user,
                note=note,
                is_withdrawal=True,
            )
        except ValidationError as exc:
            messages.error(
                request,
                exc.messages[0] if exc.messages else 'This application cannot be withdrawn.',
            )
            return render(
                request,
                'candidate/application_detail.html',
                _dashboard_context(
                    request,
                    'applications',
                    {
                        'application': application,
                        'status_history': application.status_history.select_related('changed_by').all(),
                    },
                ),
                status=400,
            )

        messages.success(
            request,
            f'Your application for "{updated.job.title}" has been withdrawn.',
        )
        return redirect('candidate:application_detail', pk=updated.pk)

    if not application.can_withdraw:
        messages.error(
            request,
            f'Applications with status "{application.get_status_display()}" cannot be withdrawn.',
        )
        return redirect('candidate:application_detail', pk=application.pk)

    return render(
        request,
        'candidate/application_confirm_withdraw.html',
        _dashboard_context(
            request,
            'applications',
            {
                'application': application,
            },
        ),
    )


@candidate_required
def application_resume_view(request, pk):
    """Serve the PDF resume attached to an application owned by the logged-in candidate."""
    application = get_object_or_404(JobApplication, pk=pk, applicant=request.user)
    if not application.resume or not application.resume.name:
        raise Http404('No resume attached to this application.')

    storage = application.resume.storage
    if not storage.exists(application.resume.name):
        raise Http404('Attached resume file could not be found.')

    filename = application.resume_original_name or os.path.basename(application.resume.name)
    response = FileResponse(
        application.resume.open('rb'),
        content_type='application/pdf',
        as_attachment=True,
        filename=filename,
    )
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@candidate_required
def notifications_view(request):
    """Display paginated notifications for the logged-in candidate with read/unread & category filtering."""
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
        'candidate/notifications.html',
        _dashboard_context(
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


@candidate_required
@require_POST
def notification_mark_read_view(request, pk):
    """Mark a single notification belonging to the logged-in candidate as read."""
    notification = get_object_or_404(CandidateNotification, pk=pk, user=request.user)
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=['is_read'])
    return redirect(_safe_next_url(request, 'candidate:notifications'))


@candidate_required
@require_POST
def notifications_mark_all_read_view(request):
    """Mark all unread notifications belonging to the logged-in candidate as read."""
    updated = CandidateNotification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    if updated:
        messages.success(request, f'Marked {updated} notification{"s" if updated != 1 else ""} as read.')
    return redirect(_safe_next_url(request, 'candidate:notifications'))
