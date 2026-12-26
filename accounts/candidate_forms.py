import re

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone

from .candidate_utils import validate_pdf_upload, validate_profile_photo
from .models import (
    CandidateEducation,
    CandidateExperience,
    CandidateSkill,
)

User = get_user_model()


class CandidateProfileForm(forms.Form):
    """Edit candidate account identity, contact details, headline, location, bio, and photo."""

    full_name = forms.CharField(
        label='Full Name',
        max_length=150,
        widget=forms.TextInput(
            attrs={'class': 'form-control tl-input', 'placeholder': 'Alex Morgan'}
        ),
    )
    email = forms.EmailField(
        label='Email Address',
        max_length=254,
        widget=forms.EmailInput(
            attrs={'class': 'form-control tl-input', 'placeholder': 'alex@example.com'}
        ),
    )
    phone_number = forms.CharField(
        label='Phone Number',
        max_length=30,
        required=False,
        widget=forms.TextInput(
            attrs={'class': 'form-control tl-input', 'placeholder': '+1 (555) 234-5678'}
        ),
    )
    headline = forms.CharField(
        label='Professional Headline',
        max_length=160,
        required=False,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control tl-input',
                'placeholder': 'e.g. Senior Python & Django Backend Developer',
            }
        ),
    )
    location = forms.CharField(
        label='Location',
        max_length=120,
        required=False,
        widget=forms.TextInput(
            attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. Austin, TX or Remote'}
        ),
    )
    about = forms.CharField(
        label='About Me / Professional Summary',
        max_length=2500,
        required=False,
        widget=forms.Textarea(
            attrs={
                'class': 'form-control tl-input',
                'rows': 4,
                'placeholder': 'Summarize your background, key strengths, and target roles...',
            }
        ),
    )
    linkedin_url = forms.URLField(
        label='LinkedIn URL',
        max_length=200,
        required=False,
        widget=forms.URLInput(
            attrs={'class': 'form-control tl-input', 'placeholder': 'https://linkedin.com/in/your-profile'}
        ),
    )
    portfolio_url = forms.URLField(
        label='Portfolio URL',
        max_length=200,
        required=False,
        widget=forms.URLInput(
            attrs={'class': 'form-control tl-input', 'placeholder': 'https://yourportfolio.com'}
        ),
    )
    github_url = forms.URLField(
        label='GitHub URL',
        max_length=200,
        required=False,
        widget=forms.URLInput(
            attrs={'class': 'form-control tl-input', 'placeholder': 'https://github.com/username'}
        ),
    )
    profile_photo = forms.FileField(
        label='Profile Photo',
        required=False,
        widget=forms.ClearableFileInput(
            attrs={
                'class': 'form-control tl-input',
                'accept': '.jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp',
            }
        ),
        help_text='Accepted formats: JPG, PNG, or WebP up to 2 MB.',
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_full_name(self):
        name = ' '.join((self.cleaned_data.get('full_name') or '').split())
        if len(name) < 2:
            raise ValidationError('Please enter your full name.')
        return name

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.user is not None:
            qs = qs.exclude(pk=self.user.pk)
        if qs.exists():
            raise ValidationError('Another account is already using this email address.')
        return email

    def clean_phone_number(self):
        phone = (self.cleaned_data.get('phone_number') or '').strip()
        if phone and not re.fullmatch(r'[0-9+\-().\s]{6,30}', phone):
            raise ValidationError('Please enter a valid phone number.')
        return phone

    def clean_profile_photo(self):
        photo = self.cleaned_data.get('profile_photo')
        if photo:
            validate_profile_photo(photo)
        return photo


class CandidateResumeForm(forms.Form):
    """Upload or replace a candidate PDF resume with server-side file validation."""

    resume = forms.FileField(
        label='Resume (PDF only)',
        widget=forms.FileInput(
            attrs={
                'class': 'form-control tl-input',
                'accept': '.pdf,application/pdf',
            }
        ),
        help_text='Upload a PDF file up to 5 MB.',
    )

    def clean_resume(self):
        uploaded = self.cleaned_data.get('resume')
        return validate_pdf_upload(uploaded)


class CandidateSkillForm(forms.ModelForm):
    """Add or edit a candidate skill while preventing case-insensitive duplicates."""

    class Meta:
        model = CandidateSkill
        fields = ['name', 'proficiency']
        widgets = {
            'name': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. Python, Django, PostgreSQL'}
            ),
            'proficiency': forms.Select(attrs={'class': 'form-select tl-input'}),
        }
        labels = {
            'name': 'Skill Name',
            'proficiency': 'Proficiency Level',
        }

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = ' '.join((self.cleaned_data.get('name') or '').split())
        if not name:
            raise ValidationError('Please enter a skill name.')
        normalized = name.lower()
        if self.user is not None:
            qs = CandidateSkill.objects.filter(user=self.user, normalized_name=normalized)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise ValidationError(f'You have already added "{name}" to your skills.')
        return name


class CandidateEducationForm(forms.ModelForm):
    """Add or edit a candidate academic qualification."""

    class Meta:
        model = CandidateEducation
        fields = ['qualification', 'institution', 'field_of_study', 'start_year', 'end_year', 'grade']
        widgets = {
            'qualification': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. B.Sc. Computer Science'}
            ),
            'institution': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. University of Texas'}
            ),
            'field_of_study': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. Software Engineering'}
            ),
            'start_year': forms.NumberInput(
                attrs={'class': 'form-control tl-input', 'min': 1950, 'max': 2035, 'placeholder': '2019'}
            ),
            'end_year': forms.NumberInput(
                attrs={'class': 'form-control tl-input', 'min': 1950, 'max': 2040, 'placeholder': '2023 (or leave blank)'}
            ),
            'grade': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. 3.8 GPA or 88% (optional)'}
            ),
        }

    def clean_start_year(self):
        start_year = self.cleaned_data.get('start_year')
        current_year = timezone.localdate().year
        if start_year is not None and (start_year < 1950 or start_year > current_year + 2):
            raise ValidationError(f'Start year must be between 1950 and {current_year + 2}.')
        return start_year

    def clean_end_year(self):
        end_year = self.cleaned_data.get('end_year')
        current_year = timezone.localdate().year
        if end_year is not None and (end_year < 1950 or end_year > current_year + 10):
            raise ValidationError(f'End year must be between 1950 and {current_year + 10}.')
        return end_year

    def clean(self):
        cleaned = super().clean()
        start_year = cleaned.get('start_year')
        end_year = cleaned.get('end_year')
        if start_year and end_year and end_year < start_year:
            self.add_error('end_year', 'End year cannot be earlier than start year.')
        return cleaned


class CandidateExperienceForm(forms.ModelForm):
    """Add or edit a candidate work experience record with strict date-range validation."""

    class Meta:
        model = CandidateExperience
        fields = [
            'job_title',
            'company_name',
            'employment_type',
            'start_date',
            'end_date',
            'is_current',
            'responsibilities',
            'description',
        ]
        widgets = {
            'job_title': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. Backend Python Developer'}
            ),
            'company_name': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. Northstar Labs'}
            ),
            'employment_type': forms.Select(attrs={'class': 'form-select tl-input'}),
            'start_date': forms.DateInput(attrs={'class': 'form-control tl-input', 'type': 'date'}),
            'end_date': forms.DateInput(attrs={'class': 'form-control tl-input', 'type': 'date'}),
            'is_current': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'responsibilities': forms.Textarea(
                attrs={
                    'class': 'form-control tl-input',
                    'rows': 3,
                    'placeholder': 'Core day-to-day responsibilities and ownership...',
                }
            ),
            'description': forms.Textarea(
                attrs={
                    'class': 'form-control tl-input',
                    'rows': 3,
                    'placeholder': 'Key achievements, measurable outcomes, and technologies used...',
                }
            ),
        }
        labels = {
            'is_current': 'I currently work here',
            'responsibilities': 'Responsibilities',
            'description': 'Job Description',
        }

    def clean_start_date(self):
        start_date = self.cleaned_data.get('start_date')
        if start_date and start_date > timezone.localdate():
            raise ValidationError('Start date cannot be in the future.')
        return start_date

    def clean(self):
        cleaned = super().clean()
        start_date = cleaned.get('start_date')
        end_date = cleaned.get('end_date')
        is_current = cleaned.get('is_current')

        if is_current:
            cleaned['end_date'] = None
        else:
            if not end_date:
                self.add_error('end_date', 'Please provide an end date or check "I currently work here".')
            elif start_date and end_date < start_date:
                self.add_error('end_date', 'End date cannot be earlier than start date.')

        return cleaned


class JobApplicationForm(forms.Form):
    """Application form requiring either the saved profile PDF resume or a newly uploaded PDF."""

    RESUME_EXISTING = 'existing'
    RESUME_UPLOAD = 'upload'

    resume_choice = forms.ChoiceField(
        label='Resume Option',
        choices=[],
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    resume_file = forms.FileField(
        label='Upload PDF Resume',
        required=False,
        widget=forms.FileInput(
            attrs={'class': 'form-control tl-input', 'accept': '.pdf,application/pdf'}
        ),
        help_text='Required when uploading a new PDF resume (max 5 MB).',
    )
    cover_letter = forms.CharField(
        label='Cover Letter (Optional)',
        max_length=3000,
        required=False,
        widget=forms.Textarea(
            attrs={
                'class': 'form-control tl-input',
                'rows': 4,
                'placeholder': 'Briefly explain why you are a strong fit for this role...',
            }
        ),
    )

    def __init__(self, *args, candidate_profile=None, **kwargs):
        self.candidate_profile = candidate_profile
        super().__init__(*args, **kwargs)
        choices = []
        if candidate_profile and candidate_profile.has_resume:
            choices.append((
                self.RESUME_EXISTING,
                f'Use saved resume ({candidate_profile.resume_original_name or "Profile Resume.pdf"})',
            ))
        choices.append((self.RESUME_UPLOAD, 'Upload a PDF resume for this application'))
        self.fields['resume_choice'].choices = choices
        if not self.is_bound:
            self.initial['resume_choice'] = (
                self.RESUME_EXISTING
                if candidate_profile and candidate_profile.has_resume
                else self.RESUME_UPLOAD
            )

    def clean(self):
        cleaned = super().clean()
        choice = cleaned.get('resume_choice')
        uploaded = cleaned.get('resume_file')

        if choice == self.RESUME_EXISTING:
            if not (self.candidate_profile and self.candidate_profile.has_resume):
                raise ValidationError('No saved profile resume was found. Please upload a PDF resume.')
        elif choice == self.RESUME_UPLOAD:
            if not uploaded:
                self.add_error('resume_file', 'Please select a PDF resume to upload.')
            else:
                try:
                    validate_pdf_upload(uploaded)
                except ValidationError as exc:
                    self.add_error('resume_file', exc)
        else:
            raise ValidationError('Please choose a valid PDF resume option.')
        return cleaned
