import os
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q

from core.validators import validate_image_upload
from jobs.models import Job
from .models import CandidateProfile, UserProfile

MAX_RESUME_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_PDF_CONTENT_TYPES = {
    '',
    'application/pdf',
    'application/x-pdf',
    'application/octet-stream',
}


def candidate_required(view_func):
    """Require an authenticated user whose UserProfile role is CANDIDATE."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        profile = getattr(request.user, 'profile', None)
        if profile is None or profile.role != UserProfile.Role.CANDIDATE:
            raise PermissionDenied('Only candidate accounts can access the candidate dashboard.')
        return view_func(request, *args, **kwargs)

    return _wrapped


def get_or_create_candidate_profile(user):
    """Return the CandidateProfile for a candidate user, creating it if missing."""
    candidate_profile, _ = CandidateProfile.objects.get_or_create(user=user)
    return candidate_profile


def validate_pdf_upload(uploaded_file):
    """Validate extension, MIME type, file size, and PDF magic bytes on the server."""
    if not uploaded_file:
        raise ValidationError('Please choose a PDF file to upload.')

    filename = uploaded_file.name or ''
    ext = os.path.splitext(filename)[1].lower()
    if ext != '.pdf':
        raise ValidationError('Only PDF (.pdf) files are accepted for resumes.')

    if uploaded_file.size <= 0:
        raise ValidationError('The uploaded PDF file appears to be empty.')

    if uploaded_file.size > MAX_RESUME_SIZE_BYTES:
        raise ValidationError('Resume file size must be 5 MB or smaller.')

    content_type = (getattr(uploaded_file, 'content_type', '') or '').lower().split(';')[0].strip()
    if content_type not in ALLOWED_PDF_CONTENT_TYPES:
        raise ValidationError('Invalid file type. Please upload a valid PDF document.')

    pos = uploaded_file.tell() if hasattr(uploaded_file, 'tell') else 0
    try:
        uploaded_file.seek(0)
        header = uploaded_file.read(5)
    finally:
        uploaded_file.seek(pos)

    if header != b'%PDF-':
        raise ValidationError('The uploaded file is not a valid PDF document.')

    return uploaded_file


def validate_profile_photo(uploaded_file):
    """Validate profile photo extension, size, and actual image payload via Pillow."""
    return validate_image_upload(uploaded_file, label='Profile photo')


def safe_original_filename(uploaded_file, max_length=255):
    """Extract a clean basename for display without path traversal segments."""
    base = os.path.basename(uploaded_file.name or 'resume.pdf').strip()
    return (base or 'resume.pdf')[:max_length]


def delete_stored_file(field_file):
    """Remove an old file from its storage backend if it exists."""
    if field_file and field_file.name:
        storage = field_file.storage
        name = field_file.name
        if storage.exists(name):
            storage.delete(name)


def get_recommended_jobs_for_candidate(user, limit=4):
    """
    Recommend active jobs matching the candidate's saved skills.
    Returns (jobs_list, matched_by_skills_bool).
    """
    candidate_skills = list(
        user.skills.values_list('normalized_name', flat=True)
    )
    base_qs = (
        Job.objects.published_eligible()
        .exclude(applications__applicant=user)
        .select_related('company', 'category')
        .order_by('-created_at')
    )

    if not candidate_skills:
        return [], False

    skill_query = Q()
    for skill in candidate_skills:
        skill_query |= (
            Q(required_skills__icontains=skill)
            | Q(title__icontains=skill)
            | Q(description__icontains=skill)
        )

    matched_jobs = list(base_qs.filter(skill_query).distinct()[:25])
    if not matched_jobs:
        return [], False

    def match_score(job):
        haystack = ' '.join([
            job.title or '',
            job.required_skills or '',
            job.description or '',
        ]).lower()
        return sum(1 for skill in candidate_skills if skill in haystack)

    matched_jobs.sort(key=lambda j: (match_score(j), j.created_at), reverse=True)
    return matched_jobs[:limit], True
