import os
import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.text import slugify


def company_logo_upload_path(instance, filename):
    ext = os.path.splitext(filename or '')[1].lower()
    if ext not in {'.jpg', '.jpeg', '.png', '.webp'}:
        ext = '.png'
    owner_part = instance.owner_id or 'unassigned'
    return f'company_logos/{owner_part}/{uuid.uuid4().hex}{ext}'


class Company(models.Model):
    """Employer organization registered on Talinkra."""

    class CompanySize(models.TextChoices):
        MICRO = '1-10', '1–10 employees'
        SMALL = '11-50', '11–50 employees'
        MEDIUM = '51-200', '51–200 employees'
        LARGE = '201-500', '201–500 employees'
        ENTERPRISE = '500+', '500+ employees'

    class VerificationStatus(models.TextChoices):
        PENDING = 'pending', 'Pending'
        UNDER_REVIEW = 'under_review', 'Under Review'
        VERIFIED = 'verified', 'Verified'
        REJECTED = 'rejected', 'Rejected'
        REQUIRES_CORRECTION = 'requires_correction', 'Requires Correction'

    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_company',
    )
    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    logo = models.ImageField(upload_to=company_logo_upload_path, blank=True, null=True)
    industry = models.CharField(max_length=120, blank=True)
    location = models.CharField(max_length=120, blank=True)
    website = models.URLField(blank=True)
    company_size = models.CharField(
        max_length=20,
        choices=CompanySize.choices,
        blank=True,
    )
    founded_year = models.PositiveSmallIntegerField(null=True, blank=True)
    contact_email = models.EmailField(blank=True)
    description = models.TextField(blank=True)
    registration_number = models.CharField(max_length=100, blank=True)
    verification_document_url = models.URLField(blank=True)
    is_featured = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    verification_status = models.CharField(
        max_length=25,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING,
        db_index=True,
    )
    verification_notes = models.TextField(blank=True)
    rejection_reason = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_companies',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_featured', 'name']
        verbose_name_plural = 'Companies'

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        # Never auto-verify by name; only preserve explicit boolean flag from trusted callers on creation.
        if self._state.adding and self.is_verified and self.verification_status == self.VerificationStatus.PENDING:
            self.verification_status = self.VerificationStatus.VERIFIED
        self.is_verified = self.verification_status == self.VerificationStatus.VERIFIED

        if not self.slug:
            base_slug = slugify(self.name) or 'company'
            slug = base_slug
            counter = 1
            while Company.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f'{base_slug}-{counter}'
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse('companies:detail', kwargs={'slug': self.slug})

    @property
    def initials(self):
        """Return up to 2 uppercase initials for monogram fallback when no logo is uploaded."""
        parts = [part[0] for part in self.name.split() if part]
        return ''.join(parts[:2]).upper() or 'CO'


class CompanyVerificationHistory(models.Model):
    """Audit trail of admin verification reviews and employer resubmissions."""

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name='verification_history',
    )
    previous_status = models.CharField(
        max_length=25,
        choices=Company.VerificationStatus.choices,
        blank=True,
    )
    new_status = models.CharField(
        max_length=25,
        choices=Company.VerificationStatus.choices,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='company_verification_actions',
    )
    notes = models.TextField(blank=True)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name_plural = 'Company Verification Histories'

    def __str__(self):
        return f'{self.company.name}: {self.previous_status or "new"} -> {self.new_status}'
