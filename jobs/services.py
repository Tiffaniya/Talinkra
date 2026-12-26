from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from accounts.candidate_utils import safe_original_filename
from .models import JobApplication


def submit_job_application(*, user, job, candidate_profile, resume_choice, resume_file=None, cover_letter=''):
    """Create a JobApplication atomically with a protected resume snapshot."""
    with transaction.atomic():
        application = JobApplication(
            job=job,
            applicant=user,
            cover_letter=(cover_letter or '').strip(),
            status=JobApplication.Status.APPLIED,
        )
        application._status_actor = user

        if resume_choice == 'existing':
            if not (candidate_profile and candidate_profile.has_resume):
                raise ValidationError('No saved profile resume found.')
            with candidate_profile.resume.open('rb') as stored_file:
                pdf_bytes = stored_file.read()
            orig_name = candidate_profile.resume_original_name or 'resume.pdf'
            application.resume.save(orig_name, ContentFile(pdf_bytes), save=False)
            application.resume_original_name = orig_name
        elif resume_choice == 'upload':
            if not resume_file:
                raise ValidationError('Please upload a valid PDF resume.')
            orig_name = safe_original_filename(resume_file)
            application.resume = resume_file
            application.resume_original_name = orig_name
        else:
            raise ValidationError('A valid PDF resume option is required to apply.')

        application.save()
    return application


def transition_application_status(*, application, new_status, actor, note='', is_withdrawal=False):
    """Validate and apply an atomic application status transition."""
    with transaction.atomic():
        locked = JobApplication.objects.select_for_update().get(pk=application.pk)
        cleaned_note = (note or '').strip()

        if is_withdrawal:
            if not locked.can_withdraw:
                raise ValidationError(
                    f'Applications with status "{locked.get_status_display()}" cannot be withdrawn.'
                )
            if new_status != JobApplication.Status.WITHDRAWN:
                raise ValidationError('Candidates can only withdraw applications.')
            locked.status = JobApplication.Status.WITHDRAWN
            locked.withdrawn_at = timezone.now()
        else:
            if not locked.can_employer_transition_to(new_status):
                raise ValidationError(
                    f'Cannot change status from "{locked.get_status_display()}" to "{new_status}".'
                )
            locked.status = new_status

        locked._status_actor = actor
        locked._status_note = cleaned_note
        locked.save()
        return locked
