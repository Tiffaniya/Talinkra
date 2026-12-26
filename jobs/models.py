from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from accounts.storage import application_resume_upload_path, private_media_storage
from companies.models import Company


class JobCategory(models.Model):
    """High-level job classification shown in Featured Categories and search filters."""

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    icon_class = models.CharField(
        max_length=60,
        default='bi-briefcase',
        help_text='Bootstrap Icon class name, e.g. bi-code-slash',
    )
    display_order = models.PositiveSmallIntegerField(default=0)
    is_featured = models.BooleanField(default=True)

    class Meta:
        ordering = ['display_order', 'name']
        verbose_name_plural = 'Job Categories'

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class JobQuerySet(models.QuerySet):
    """Reusable queryset helpers for public visibility and deadline eligibility."""

    def published_eligible(self):
        today = timezone.localdate()
        return self.filter(
            status=Job.Status.PUBLISHED,
            is_active=True,
            moderation_status=Job.ModerationStatus.APPROVED,
        ).filter(
            Q(application_deadline__isnull=True) | Q(application_deadline__gte=today)
        )


class Job(models.Model):
    """Individual job opportunity posted by a company."""

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        PUBLISHED = 'published', 'Published'
        INACTIVE = 'inactive', 'Inactive'
        CLOSED = 'closed', 'Closed'

    class WorkMode(models.TextChoices):
        ON_SITE = 'on_site', 'On-site'
        HYBRID = 'hybrid', 'Hybrid'
        REMOTE = 'remote', 'Remote'

    class EmploymentType(models.TextChoices):
        FULL_TIME = 'full_time', 'Full-time'
        PART_TIME = 'part_time', 'Part-time'
        CONTRACT = 'contract', 'Contract'
        INTERNSHIP = 'internship', 'Internship'
        FREELANCE = 'freelance', 'Freelance'

    class ExperienceLevel(models.TextChoices):
        ENTRY = 'entry', 'Entry Level'
        MID = 'mid', 'Mid Level'
        SENIOR = 'senior', 'Senior Level'
        LEAD = 'lead', 'Lead / Executive'

    class ModerationStatus(models.TextChoices):
        PENDING = 'pending', 'Pending Review'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        REQUIRES_CORRECTION = 'requires_correction', 'Requires Correction'

    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=210, unique=True, blank=True)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='jobs')
    category = models.ForeignKey(
        JobCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='jobs',
    )
    location = models.CharField(max_length=140, blank=True)
    work_mode = models.CharField(
        max_length=20,
        choices=WorkMode.choices,
        default=WorkMode.ON_SITE,
    )
    is_remote = models.BooleanField(default=False)
    employment_type = models.CharField(
        max_length=20,
        choices=EmploymentType.choices,
        default=EmploymentType.FULL_TIME,
    )
    experience_level = models.CharField(
        max_length=20,
        choices=ExperienceLevel.choices,
        default=ExperienceLevel.MID,
    )
    salary_min = models.PositiveIntegerField(null=True, blank=True)
    salary_max = models.PositiveIntegerField(null=True, blank=True)
    salary_currency = models.CharField(max_length=8, default='USD')
    application_deadline = models.DateField(null=True, blank=True)
    description = models.TextField()
    responsibilities = models.TextField(blank=True)
    required_skills = models.CharField(
        max_length=300,
        blank=True,
        help_text='Comma-separated skills for search and display.',
    )
    qualifications = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PUBLISHED,
    )
    is_active = models.BooleanField(default=True)
    moderation_status = models.CharField(
        max_length=25,
        choices=ModerationStatus.choices,
        default=ModerationStatus.APPROVED,
        db_index=True,
    )
    moderation_notes = models.TextField(blank=True)
    rejection_reason = models.TextField(blank=True)
    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='moderated_jobs',
    )
    moderated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = JobQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(
                fields=['status', 'is_active', 'moderation_status', '-created_at'],
                name='job_public_vis_idx',
            ),
            models.Index(fields=['application_deadline'], name='job_deadline_idx'),
        ]

    def __str__(self):
        return f'{self.title} at {self.company.name}'

    def save(self, *args, **kwargs):
        # Preserve backwards compatibility for callers passing legacy boolean flags on creation.
        if self._state.adding:
            if self.is_remote and self.work_mode == self.WorkMode.ON_SITE:
                self.work_mode = self.WorkMode.REMOTE
            if not self.is_active and self.status == self.Status.PUBLISHED:
                self.status = self.Status.INACTIVE

        self.is_remote = self.work_mode == self.WorkMode.REMOTE
        self.is_active = self.status == self.Status.PUBLISHED

        if not self.slug:
            base_slug = slugify(f'{self.title}-{self.company.name}') or 'job'
            slug = base_slug[:190]
            counter = 1
            while Job.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f'{base_slug[:180]}-{counter}'
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @classmethod
    def close_expired_for_company(cls, company):
        """Mark expired published jobs for a company as closed."""
        if company is None:
            return 0
        today = timezone.localdate()
        return cls.objects.filter(
            company=company,
            status=cls.Status.PUBLISHED,
            application_deadline__lt=today,
        ).update(status=cls.Status.CLOSED, is_active=False)

    @property
    def is_expired(self):
        return bool(self.application_deadline and self.application_deadline < timezone.localdate())

    @property
    def is_open_for_applications(self):
        return (
            self.status == self.Status.PUBLISHED
            and self.is_active
            and self.moderation_status == self.ModerationStatus.APPROVED
            and not self.is_expired
        )

    def get_absolute_url(self):
        return reverse('jobs:detail', kwargs={'slug': self.slug})

    @property
    def location_display(self):
        """Show clean Remote / Hybrid / location label on job cards."""
        if self.work_mode == self.WorkMode.REMOTE or self.is_remote:
            return f'{self.location} (Remote)' if self.location else 'Remote'
        if self.work_mode == self.WorkMode.HYBRID:
            return f'{self.location} (Hybrid)' if self.location else 'Hybrid'
        return self.location or 'On-site'

    @property
    def salary_display(self):
        """Return formatted salary range only when salary numbers are provided."""
        if self.salary_min and self.salary_max:
            return f'{self.salary_currency} {self.salary_min:,} - {self.salary_max:,}'
        if self.salary_min:
            return f'From {self.salary_currency} {self.salary_min:,}'
        if self.salary_max:
            return f'Up to {self.salary_currency} {self.salary_max:,}'
        return ''

    @property
    def skills_list(self):
        if not self.required_skills:
            return []
        return [skill.strip() for skill in self.required_skills.split(',') if skill.strip()]


class JobApplication(models.Model):
    """Tracks candidate applications and successful hiring connections."""

    class Status(models.TextChoices):
        APPLIED = 'applied', 'Applied'
        REVIEWING = 'reviewing', 'Under Review'
        SHORTLISTED = 'shortlisted', 'Shortlisted'
        INTERVIEW = 'interview', 'Interview'
        REJECTED = 'rejected', 'Rejected'
        ACCEPTED = 'accepted', 'Accepted'
        WITHDRAWN = 'withdrawn', 'Withdrawn'
        HIRED = 'hired', 'Hired'
        CLOSED = 'closed', 'Closed'

    EMPLOYER_ALLOWED_TRANSITIONS = {
        Status.APPLIED: {Status.REVIEWING, Status.SHORTLISTED, Status.REJECTED, Status.ACCEPTED},
        Status.REVIEWING: {Status.SHORTLISTED, Status.REJECTED, Status.ACCEPTED},
        Status.SHORTLISTED: {Status.REVIEWING, Status.REJECTED, Status.ACCEPTED},
        Status.INTERVIEW: {Status.SHORTLISTED, Status.REJECTED, Status.ACCEPTED},
        Status.ACCEPTED: set(),
        Status.REJECTED: set(),
        Status.WITHDRAWN: set(),
        Status.HIRED: set(),
        Status.CLOSED: set(),
    }

    WITHDRAWABLE_STATUSES = {
        Status.APPLIED,
        Status.REVIEWING,
        Status.SHORTLISTED,
        Status.INTERVIEW,
    }

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name='applications')
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='job_applications',
    )
    resume = models.FileField(
        storage=private_media_storage,
        upload_to=application_resume_upload_path,
        blank=True,
        null=True,
    )
    resume_original_name = models.CharField(max_length=255, blank=True)
    cover_letter = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.APPLIED)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['job', 'applicant'], name='unique_job_applicant')
        ]

    def __str__(self):
        return f'{self.applicant} -> {self.job.title} ({self.status})'

    @property
    def can_withdraw(self):
        return self.status in self.WITHDRAWABLE_STATUSES

    def allowed_employer_transitions(self):
        return self.EMPLOYER_ALLOWED_TRANSITIONS.get(self.status, set())

    def can_employer_transition_to(self, new_status):
        return new_status in self.allowed_employer_transitions()


class ApplicationStatusHistory(models.Model):
    """Auditable status transition log for job applications."""

    application = models.ForeignKey(
        JobApplication,
        on_delete=models.CASCADE,
        related_name='status_history',
    )
    previous_status = models.CharField(
        max_length=20,
        choices=JobApplication.Status.choices,
        blank=True,
    )
    new_status = models.CharField(
        max_length=20,
        choices=JobApplication.Status.choices,
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='application_status_changes',
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name_plural = 'Application Status Histories'

    def __str__(self):
        return f'Application #{self.application_id}: {self.previous_status or "new"} -> {self.new_status}'


class SavedJob(models.Model):
    """Stores jobs bookmarked by a candidate without duplicate entries."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='saved_jobs',
    )
    job = models.ForeignKey(
        Job,
        on_delete=models.CASCADE,
        related_name='saved_by',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['user', 'job'], name='unique_saved_job_per_user')
        ]

    def __str__(self):
        return f'{self.user.username} saved {self.job.title}'


class JobReport(models.Model):
    """User-submitted report against suspicious, misleading, or inappropriate job postings."""

    class Reason(models.TextChoices):
        FAKE_JOB = 'fake_job', 'Fake job'
        MISLEADING_INFO = 'misleading_info', 'Misleading information'
        SUSPICIOUS_EMPLOYER = 'suspicious_employer', 'Suspicious employer'
        SPAM = 'spam', 'Spam'
        INAPPROPRIATE_CONTENT = 'inappropriate_content', 'Inappropriate content'
        OTHER = 'other', 'Other'

    class Status(models.TextChoices):
        OPEN = 'open', 'Open'
        UNDER_REVIEW = 'under_review', 'Under Review'
        RESOLVED = 'resolved', 'Resolved'
        DISMISSED = 'dismissed', 'Dismissed'

    job = models.ForeignKey(
        Job,
        on_delete=models.CASCADE,
        related_name='reports',
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='job_reports',
    )
    reason = models.CharField(max_length=30, choices=Reason.choices)
    details = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_job_reports',
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_job_reports',
    )
    resolution_note = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['job', 'reporter'], name='unique_job_report_per_user')
        ]
        indexes = [
            models.Index(fields=['status', '-created_at'], name='jobreport_status_created_idx'),
        ]

    def __str__(self):
        return f'Report #{self.pk}: {self.job.title} ({self.get_reason_display()})'
