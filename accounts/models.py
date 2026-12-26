from django.conf import settings
from django.db import models

from .storage import (
    candidate_photo_upload_path,
    candidate_resume_upload_path,
    private_media_storage,
)


class UserProfile(models.Model):
    """Distinguishes job seekers and employers for platform statistics and workflows."""

    class Role(models.TextChoices):
        CANDIDATE = 'candidate', 'Job Seeker'
        EMPLOYER = 'employer', 'Employer'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CANDIDATE)
    phone_number = models.CharField(max_length=30, blank=True)
    company = models.ForeignKey(
        'companies.Company',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='team_members',
    )
    company_name = models.CharField(max_length=150, blank=True)
    accepted_terms = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_candidate(self):
        return self.role == self.Role.CANDIDATE

    @property
    def is_employer(self):
        return self.role == self.Role.EMPLOYER

    @property
    def display_name(self):
        return self.user.get_full_name().strip() or self.user.username

    def __str__(self):
        return f'{self.user.username} ({self.get_role_display()})'


class CandidateProfile(models.Model):
    """Extended profile, photo, and private PDF resume for job seekers."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='candidate_profile',
    )
    profile_photo = models.ImageField(
        upload_to=candidate_photo_upload_path,
        blank=True,
        null=True,
    )
    headline = models.CharField(max_length=160, blank=True)
    location = models.CharField(max_length=120, blank=True)
    about = models.TextField(blank=True)
    linkedin_url = models.URLField(blank=True)
    portfolio_url = models.URLField(blank=True)
    github_url = models.URLField(blank=True)
    resume = models.FileField(
        storage=private_media_storage,
        upload_to=candidate_resume_upload_path,
        blank=True,
        null=True,
    )
    resume_original_name = models.CharField(max_length=255, blank=True)
    resume_uploaded_at = models.DateTimeField(null=True, blank=True)
    resume_size = models.PositiveIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Candidate Profile: {self.user.username}'

    @property
    def has_resume(self):
        return bool(self.resume and self.resume.name)

    def get_completion_data(self):
        """Calculate real profile completion percentage from database fields and related records."""
        user_profile = getattr(self.user, 'profile', None)
        checks = [
            {
                'label': 'Full name',
                'completed': bool(self.user.get_full_name().strip()),
                'url_name': 'candidate:profile',
            },
            {
                'label': 'Email address',
                'completed': bool((self.user.email or '').strip()),
                'url_name': 'candidate:profile',
            },
            {
                'label': 'Phone number',
                'completed': bool(user_profile and user_profile.phone_number.strip()),
                'url_name': 'candidate:profile',
            },
            {
                'label': 'Profile photo',
                'completed': bool(self.profile_photo),
                'url_name': 'candidate:profile',
            },
            {
                'label': 'Professional headline',
                'completed': bool(self.headline.strip()),
                'url_name': 'candidate:profile',
            },
            {
                'label': 'Location',
                'completed': bool(self.location.strip()),
                'url_name': 'candidate:profile',
            },
            {
                'label': 'About me summary',
                'completed': bool(self.about.strip()),
                'url_name': 'candidate:profile',
            },
            {
                'label': 'PDF Resume',
                'completed': self.has_resume,
                'url_name': 'candidate:resume',
            },
            {
                'label': 'Skills',
                'completed': self.user.skills.exists(),
                'url_name': 'candidate:skills',
            },
            {
                'label': 'Education',
                'completed': self.user.educations.exists(),
                'url_name': 'candidate:skills',
            },
            {
                'label': 'Work experience',
                'completed': self.user.experiences.exists(),
                'url_name': 'candidate:experience',
            },
        ]
        total_count = len(checks)
        completed_count = sum(1 for item in checks if item['completed'])
        percentage = round((completed_count / total_count) * 100) if total_count else 0
        return {
            'percentage': percentage,
            'completed_count': completed_count,
            'total_count': total_count,
            'items': checks,
            'missing_items': [item for item in checks if not item['completed']],
        }


class CandidateSkill(models.Model):
    """Individual skill attached to a candidate account without case-insensitive duplicates."""

    class Proficiency(models.TextChoices):
        BEGINNER = 'beginner', 'Beginner'
        INTERMEDIATE = 'intermediate', 'Intermediate'
        ADVANCED = 'advanced', 'Advanced'
        EXPERT = 'expert', 'Expert'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='skills',
    )
    name = models.CharField(max_length=80)
    normalized_name = models.CharField(max_length=80, editable=False)
    proficiency = models.CharField(
        max_length=20,
        choices=Proficiency.choices,
        default=Proficiency.INTERMEDIATE,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'normalized_name'],
                name='unique_candidate_skill_per_user',
            )
        ]

    def save(self, *args, **kwargs):
        self.name = ' '.join((self.name or '').split())
        self.normalized_name = self.name.lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} ({self.get_proficiency_display()})'


class CandidateEducation(models.Model):
    """Academic qualification record for a candidate."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='educations',
    )
    qualification = models.CharField(max_length=120)
    institution = models.CharField(max_length=160)
    field_of_study = models.CharField(max_length=140)
    start_year = models.PositiveSmallIntegerField()
    end_year = models.PositiveSmallIntegerField(null=True, blank=True)
    grade = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-end_year', '-start_year', '-created_at']

    def __str__(self):
        return f'{self.qualification} - {self.institution}'


class CandidateExperience(models.Model):
    """Work history record for a candidate."""

    class EmploymentType(models.TextChoices):
        FULL_TIME = 'full_time', 'Full-time'
        PART_TIME = 'part_time', 'Part-time'
        CONTRACT = 'contract', 'Contract'
        INTERNSHIP = 'internship', 'Internship'
        FREELANCE = 'freelance', 'Freelance'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='experiences',
    )
    job_title = models.CharField(max_length=140)
    company_name = models.CharField(max_length=150)
    employment_type = models.CharField(
        max_length=20,
        choices=EmploymentType.choices,
        default=EmploymentType.FULL_TIME,
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)
    responsibilities = models.TextField(blank=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-is_current', '-start_date', '-created_at']

    def __str__(self):
        return f'{self.job_title} at {self.company_name}'


class CandidateNotification(models.Model):
    """Database-backed in-app notifications scoped to a candidate, employer, or admin user."""

    class Category(models.TextChoices):
        APPLICATION = 'application', 'Application'
        VERIFICATION = 'verification', 'Verification'
        MODERATION = 'moderation', 'Job Moderation'
        REPORT = 'report', 'Job Report'
        COMMUNICATION = 'communication', 'Communication'
        ANNOUNCEMENT = 'announcement', 'Announcement'
        SYSTEM = 'system', 'System'

    class NotificationType(models.TextChoices):
        APPLICATION_SUBMITTED = 'application_submitted', 'Application Submitted'
        APPLICATION_RECEIVED = 'application_received', 'New Application Received'
        APPLICATION_WITHDRAWN = 'application_withdrawn', 'Application Withdrawn'
        STATUS_UPDATED = 'status_updated', 'Application Status Updated'
        EMPLOYER_VERIFICATION = 'employer_verification', 'Employer Verification Update'
        JOB_MODERATION = 'job_moderation', 'Job Moderation Update'
        JOB_REPORT = 'job_report', 'Job Report Update'
        MESSAGE_RECEIVED = 'message_received', 'New Message'
        ANNOUNCEMENT = 'announcement', 'Platform Announcement'
        JOB_ALERT = 'job_alert', 'Job Recommendation'
        PROFILE_UPDATE = 'profile_update', 'Profile Update'
        SYSTEM = 'system', 'System Notice'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    title = models.CharField(max_length=160)
    message = models.TextField()
    category = models.CharField(
        max_length=25,
        choices=Category.choices,
        default=Category.SYSTEM,
        db_index=True,
    )
    notification_type = models.CharField(
        max_length=30,
        choices=NotificationType.choices,
        default=NotificationType.SYSTEM,
    )
    related_job = models.ForeignKey(
        'jobs.Job',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications',
    )
    related_application = models.ForeignKey(
        'jobs.JobApplication',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications',
    )
    related_company = models.ForeignKey(
        'companies.Company',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notifications',
    )
    action_url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    _TYPE_CATEGORY_MAP = {
        NotificationType.APPLICATION_SUBMITTED: Category.APPLICATION,
        NotificationType.APPLICATION_RECEIVED: Category.APPLICATION,
        NotificationType.APPLICATION_WITHDRAWN: Category.APPLICATION,
        NotificationType.STATUS_UPDATED: Category.APPLICATION,
        NotificationType.EMPLOYER_VERIFICATION: Category.VERIFICATION,
        NotificationType.JOB_MODERATION: Category.MODERATION,
        NotificationType.JOB_REPORT: Category.REPORT,
        NotificationType.MESSAGE_RECEIVED: Category.COMMUNICATION,
        NotificationType.ANNOUNCEMENT: Category.ANNOUNCEMENT,
        NotificationType.JOB_ALERT: Category.SYSTEM,
        NotificationType.PROFILE_UPDATE: Category.SYSTEM,
        NotificationType.SYSTEM: Category.SYSTEM,
    }

    _TYPE_ICON_MAP = {
        NotificationType.APPLICATION_SUBMITTED: 'bi-send-check',
        NotificationType.APPLICATION_RECEIVED: 'bi-person-plus',
        NotificationType.APPLICATION_WITHDRAWN: 'bi-arrow-counterclockwise',
        NotificationType.STATUS_UPDATED: 'bi-arrow-repeat',
        NotificationType.EMPLOYER_VERIFICATION: 'bi-patch-check',
        NotificationType.JOB_MODERATION: 'bi-shield-check',
        NotificationType.JOB_REPORT: 'bi-flag',
        NotificationType.MESSAGE_RECEIVED: 'bi-chat-dots',
        NotificationType.ANNOUNCEMENT: 'bi-megaphone',
        NotificationType.JOB_ALERT: 'bi-briefcase',
        NotificationType.PROFILE_UPDATE: 'bi-person-check',
        NotificationType.SYSTEM: 'bi-bell',
    }

    _TYPE_BADGE_MAP = {
        NotificationType.APPLICATION_SUBMITTED: 'tl-badge--blue',
        NotificationType.APPLICATION_RECEIVED: 'tl-badge--teal',
        NotificationType.APPLICATION_WITHDRAWN: 'tl-badge--navy',
        NotificationType.STATUS_UPDATED: 'tl-badge--blue',
        NotificationType.EMPLOYER_VERIFICATION: 'tl-badge--teal',
        NotificationType.JOB_MODERATION: 'tl-badge--blue',
        NotificationType.JOB_REPORT: 'tl-badge--navy',
        NotificationType.MESSAGE_RECEIVED: 'tl-badge--teal',
        NotificationType.ANNOUNCEMENT: 'tl-badge--blue',
        NotificationType.JOB_ALERT: 'tl-badge--teal',
        NotificationType.PROFILE_UPDATE: 'tl-badge--navy',
        NotificationType.SYSTEM: 'tl-badge--navy',
    }

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'is_read', '-created_at'], name='notif_user_read_created_idx'),
        ]

    def save(self, *args, **kwargs):
        if self.category == self.Category.SYSTEM and self.notification_type != self.NotificationType.SYSTEM:
            self.category = self._TYPE_CATEGORY_MAP.get(self.notification_type, self.Category.SYSTEM)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.user.username}: {self.title}'

    @property
    def type_icon(self):
        return self._TYPE_ICON_MAP.get(self.notification_type, 'bi-bell')

    @property
    def type_badge_class(self):
        return self._TYPE_BADGE_MAP.get(self.notification_type, 'tl-badge--navy')
