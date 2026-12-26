import re

from django import forms
from django.contrib.auth import authenticate, get_user_model, password_validation
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.core.exceptions import ValidationError
from django.db import transaction

from companies.models import Company
from .models import UserProfile

User = get_user_model()


def _split_full_name(full_name: str) -> tuple[str, str]:
    """Split a display name into Django's first_name and last_name fields."""
    parts = full_name.strip().split(None, 1)
    first_name = parts[0][:150] if parts else ''
    last_name = parts[1][:150] if len(parts) > 1 else ''
    return first_name, last_name


def _generate_unique_username(email: str) -> str:
    """Create a clean, unique username derived from the user's email address."""
    local_part = email.split('@', 1)[0]
    base = re.sub(r'[^a-zA-Z0-9._+-]', '', local_part)[:120] or 'user'
    candidate = base
    counter = 1
    while User.objects.filter(username__iexact=candidate).exists():
        suffix = f'_{counter}'
        candidate = f'{base[: 150 - len(suffix)]}{suffix}'
        counter += 1
    return candidate


class LoginForm(forms.Form):
    """Email-or-username login form with optional Remember Me session persistence."""

    identifier = forms.CharField(
        label='Email or Username',
        max_length=254,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control tl-input',
                'placeholder': 'you@example.com or username',
                'autocomplete': 'username',
                'autofocus': True,
            }
        ),
    )
    password = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control tl-input tl-password-input',
                'placeholder': 'Enter your password',
                'autocomplete': 'current-password',
            }
        ),
    )
    remember_me = forms.BooleanField(
        label='Remember me on this device',
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        identifier = (cleaned_data.get('identifier') or '').strip()
        password = cleaned_data.get('password')

        if identifier and password:
            self.user_cache = authenticate(
                self.request,
                username=identifier,
                password=password,
            )
            if self.user_cache is None:
                raise ValidationError(
                    'Invalid email/username or password. Please verify your credentials and try again.',
                    code='invalid_login',
                )
            if not self.user_cache.is_active:
                raise ValidationError(
                    'This account is inactive. Please contact Talinkra support.',
                    code='inactive',
                )
        return cleaned_data

    def get_user(self):
        return self.user_cache


class BaseRegistrationForm(forms.Form):
    """Shared registration validation and atomic user/profile persistence."""

    password1 = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control tl-input tl-password-input',
                'placeholder': 'Create a strong password',
                'autocomplete': 'new-password',
            }
        ),
        help_text='Use at least 8 characters with letters and numbers.',
    )
    password2 = forms.CharField(
        label='Confirm Password',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control tl-input tl-password-input',
                'placeholder': 'Re-enter your password',
                'autocomplete': 'new-password',
            }
        ),
    )
    accept_terms = forms.BooleanField(
        required=True,
        error_messages={
            'required': 'You must accept the Terms and Conditions and Privacy Policy to create an account.',
        },
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError(
                'An account with this email address already exists. Please sign in or reset your password.'
            )
        return email

    def clean_password2(self):
        password1 = self.cleaned_data.get('password1')
        password2 = self.cleaned_data.get('password2')

        if password1 and password2 and password1 != password2:
            raise ValidationError('Passwords do not match. Please enter the same password twice.')

        if password2:
            email = (self.cleaned_data.get('email') or '').strip()
            stub_user = User(username=_generate_unique_username(email or 'user'), email=email)
            password_validation.validate_password(password2, stub_user)

        return password2

    def clean_phone_number(self):
        phone = (self.cleaned_data.get('phone_number') or '').strip()
        if phone and not re.fullmatch(r'[0-9+\-().\s]{6,30}', phone):
            raise ValidationError('Please enter a valid phone number.')
        return phone

    def _create_user_with_profile(
        self,
        *,
        full_name: str,
        role: str,
        phone_number: str = '',
        company_name: str = '',
    ):
        if role not in (UserProfile.Role.CANDIDATE, UserProfile.Role.EMPLOYER):
            raise ValueError('Public registration only supports candidate and employer roles.')

        email = self.cleaned_data['email']
        password = self.cleaned_data['password2']
        first_name, last_name = _split_full_name(full_name)
        username = _generate_unique_username(email)

        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
            )
            company = None
            if role == UserProfile.Role.EMPLOYER and company_name:
                cleaned_company = company_name.strip()
                company = Company.objects.create(
                    owner=user,
                    name=cleaned_company,
                )

            UserProfile.objects.create(
                user=user,
                role=role,
                phone_number=phone_number.strip(),
                company=company,
                company_name=company_name.strip(),
                accepted_terms=bool(self.cleaned_data.get('accept_terms')),
            )
        if company is not None:
            from django.urls import reverse
            from accounts.models import CandidateNotification
            from communications.services import notify_admins

            notify_admins(
                title=f'New Company Pending Verification: {company.name}',
                message=f'{company.name} registered via employer sign-up and awaits verification.',
                notification_type=CandidateNotification.NotificationType.EMPLOYER_VERIFICATION,
                category=CandidateNotification.Category.VERIFICATION,
                related_company=company,
                action_url=reverse('admin_dashboard:company_detail', args=[company.pk]),
            )
        return user


class CandidateRegistrationForm(BaseRegistrationForm):
    """Public sign-up form for job seekers."""

    full_name = forms.CharField(
        label='Full Name',
        max_length=150,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control tl-input',
                'placeholder': 'Alex Morgan',
                'autocomplete': 'name',
            }
        ),
    )
    email = forms.EmailField(
        label='Email Address',
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                'class': 'form-control tl-input',
                'placeholder': 'alex@example.com',
                'autocomplete': 'email',
            }
        ),
    )
    phone_number = forms.CharField(
        label='Phone Number (Optional)',
        max_length=30,
        required=False,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control tl-input',
                'placeholder': '+1 (555) 234-5678',
                'autocomplete': 'tel',
            }
        ),
    )

    field_order = ['full_name', 'email', 'phone_number', 'password1', 'password2', 'accept_terms']

    def save(self):
        return self._create_user_with_profile(
            full_name=self.cleaned_data['full_name'],
            role=UserProfile.Role.CANDIDATE,
            phone_number=self.cleaned_data.get('phone_number', ''),
        )


class EmployerRegistrationForm(BaseRegistrationForm):
    """Public sign-up form for hiring employers."""

    contact_name = forms.CharField(
        label='Contact Person Name',
        max_length=150,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control tl-input',
                'placeholder': 'Jordan Lee',
                'autocomplete': 'name',
            }
        ),
    )
    email = forms.EmailField(
        label='Work Email',
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                'class': 'form-control tl-input',
                'placeholder': 'jordan@company.com',
                'autocomplete': 'email',
            }
        ),
    )
    company_name = forms.CharField(
        label='Company Name',
        max_length=150,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control tl-input',
                'placeholder': 'Northstar Labs',
                'autocomplete': 'organization',
            }
        ),
    )
    phone_number = forms.CharField(
        label='Phone Number (Optional)',
        max_length=30,
        required=False,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control tl-input',
                'placeholder': '+1 (555) 234-5678',
                'autocomplete': 'tel',
            }
        ),
    )

    field_order = [
        'contact_name',
        'email',
        'company_name',
        'phone_number',
        'password1',
        'password2',
        'accept_terms',
    ]

    def clean_company_name(self):
        company_name = ' '.join((self.cleaned_data.get('company_name') or '').split())
        if len(company_name) < 2:
            raise ValidationError('Please enter your company name.')
        if Company.objects.filter(name__iexact=company_name).exists():
            raise ValidationError(
                'A company with this name is already registered on Talinkra. '
                'Please use a distinct organization name or contact support.'
            )
        return company_name

    def save(self):
        return self._create_user_with_profile(
            full_name=self.cleaned_data['contact_name'],
            role=UserProfile.Role.EMPLOYER,
            phone_number=self.cleaned_data.get('phone_number', ''),
            company_name=self.cleaned_data['company_name'],
        )


class TalinkraPasswordResetForm(PasswordResetForm):
    """Styled password reset request form matching the Talinkra design system."""

    email = forms.EmailField(
        label='Account Email',
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                'class': 'form-control tl-input',
                'placeholder': 'you@example.com',
                'autocomplete': 'email',
            }
        ),
    )


class TalinkraSetPasswordForm(SetPasswordForm):
    """Styled new password form used during password reset confirmation."""

    new_password1 = forms.CharField(
        label='New Password',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control tl-input tl-password-input',
                'placeholder': 'Enter a new password',
                'autocomplete': 'new-password',
            }
        ),
        help_text=password_validation.password_validators_help_text_html(),
    )
    new_password2 = forms.CharField(
        label='Confirm New Password',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'class': 'form-control tl-input tl-password-input',
                'placeholder': 'Confirm your new password',
                'autocomplete': 'new-password',
            }
        ),
    )
