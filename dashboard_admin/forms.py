from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from accounts.models import CandidateNotification, UserProfile
from .models import PlatformSettings

User = get_user_model()


class AdminUserEditForm(forms.ModelForm):
    """Permitted user fields editable by authorized administrators (never passwords)."""

    phone_number = forms.CharField(
        required=False,
        max_length=30,
        widget=forms.TextInput(attrs={'class': 'form-control tl-input'}),
    )

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control tl-input'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control tl-input'}),
            'email': forms.EmailInput(attrs={'class': 'form-control tl-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        profile = getattr(self.instance, 'profile', None)
        if profile is not None:
            self.fields['phone_number'].initial = profile.phone_number

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if email and User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError('Another user is already registered with this email address.')
        return email

    def save(self, commit=True):
        user = super().save(commit=commit)
        profile = getattr(user, 'profile', None)
        if commit and profile is not None:
            profile.phone_number = (self.cleaned_data.get('phone_number') or '').strip()
            profile.save(update_fields=['phone_number'])
        return user


class AdminAnnouncementForm(forms.Form):
    """Send a platform-wide or role-targeted announcement notification."""

    AUDIENCE_CHOICES = [
        ('all', 'All Active Users'),
        ('candidates', 'Candidates Only'),
        ('employers', 'Employers Only'),
    ]

    audience = forms.ChoiceField(
        choices=AUDIENCE_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select tl-input'}),
    )
    title = forms.CharField(
        max_length=160,
        widget=forms.TextInput(
            attrs={'class': 'form-control tl-input', 'placeholder': 'Announcement headline'}
        ),
    )
    message = forms.CharField(
        max_length=1000,
        widget=forms.Textarea(
            attrs={
                'class': 'form-control tl-input',
                'rows': 3,
                'placeholder': 'Write a clear announcement message for users...',
            }
        ),
    )
    action_url = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(
            attrs={'class': 'form-control tl-input', 'placeholder': 'Optional internal path, e.g. /jobs/'}
        ),
    )

    def clean_action_url(self):
        url = (self.cleaned_data.get('action_url') or '').strip()
        if url and not url.startswith('/'):
            raise ValidationError('Action link must be an internal site path starting with "/".')
        return url


class PlatformSettingsForm(forms.ModelForm):
    """Manage platform governance, moderation, and communication settings."""

    class Meta:
        model = PlatformSettings
        fields = [
            'require_job_approval',
            'require_verified_company_to_publish',
            'allow_job_reporting',
            'allow_candidate_employer_messaging',
            'maintenance_notice',
        ]
        widgets = {
            'require_job_approval': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'require_verified_company_to_publish': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'allow_job_reporting': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'allow_candidate_employer_messaging': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'maintenance_notice': forms.TextInput(
                attrs={
                    'class': 'form-control tl-input',
                    'placeholder': 'Optional banner notice shown to logged-in users (leave blank to disable)',
                }
            ),
        }
