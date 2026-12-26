from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from core.validators import validate_image_upload
from .models import Company

MAX_COMPANY_LOGO_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


class CompanyProfileForm(forms.ModelForm):
    """Create or edit an employer's company profile with duplicate-name validation."""

    class Meta:
        model = Company
        fields = [
            'name',
            'industry',
            'location',
            'website',
            'company_size',
            'founded_year',
            'contact_email',
            'registration_number',
            'verification_document_url',
            'description',
        ]
        widgets = {
            'name': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. Northstar Labs'}
            ),
            'industry': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. Software Engineering'}
            ),
            'location': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. Austin, TX or Remote'}
            ),
            'website': forms.URLInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'https://example.com'}
            ),
            'company_size': forms.Select(attrs={'class': 'form-select tl-input'}),
            'founded_year': forms.NumberInput(
                attrs={'class': 'form-control tl-input', 'min': 1800, 'placeholder': 'e.g. 2019'}
            ),
            'contact_email': forms.EmailInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'hiring@company.com'}
            ),
            'registration_number': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'Optional business/tax ID'}
            ),
            'verification_document_url': forms.URLInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'https://company.com/verification-doc'}
            ),
            'description': forms.Textarea(
                attrs={
                    'class': 'form-control tl-input',
                    'rows': 4,
                    'placeholder': 'Describe your company mission, team culture, and what you build...',
                }
            ),
        }
        labels = {
            'name': 'Company Name',
            'industry': 'Industry',
            'location': 'Headquarters / Location',
            'website': 'Company Website',
            'company_size': 'Company Size',
            'founded_year': 'Founded Year',
            'contact_email': 'Recruiting Contact Email',
            'registration_number': 'Business Registration Number (Optional)',
            'verification_document_url': 'Verification Document URL (Optional)',
            'description': 'About the Company',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['industry'].required = True
        self.fields['location'].required = True

    def clean_name(self):
        name = ' '.join((self.cleaned_data.get('name') or '').split())
        if len(name) < 2:
            raise ValidationError('Please enter a valid company name.')
        qs = Company.objects.filter(name__iexact=name)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError(
                'A company with this name is already registered on Talinkra.'
            )
        return name

    def clean_industry(self):
        industry = ' '.join((self.cleaned_data.get('industry') or '').split())
        if len(industry) < 2:
            raise ValidationError('Please specify your company industry.')
        return industry

    def clean_location(self):
        location = ' '.join((self.cleaned_data.get('location') or '').split())
        if len(location) < 2:
            raise ValidationError('Please specify your company location.')
        return location

    def clean_founded_year(self):
        year = self.cleaned_data.get('founded_year')
        current_year = timezone.localdate().year
        if year is not None and (year < 1800 or year > current_year):
            raise ValidationError(f'Founded year must be between 1800 and {current_year}.')
        return year


class CompanyLogoForm(forms.ModelForm):
    """Upload or replace a company logo mapped directly to Company.logo."""

    class Meta:
        model = Company
        fields = ['logo']
        field_classes = {'logo': forms.FileField}
        widgets = {
            'logo': forms.FileInput(
                attrs={
                    'class': 'form-control tl-input',
                    'accept': '.jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp',
                }
            ),
        }
        labels = {
            'logo': 'Company Logo',
        }
        help_texts = {
            'logo': 'Accepted formats: JPG, JPEG, PNG, or WebP up to 5 MB.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['logo'].required = True

    def clean_logo(self):
        uploaded = self.cleaned_data.get('logo')
        if not isinstance(uploaded, UploadedFile):
            raise ValidationError('Please choose a logo image to upload.')
        return validate_image_upload(
            uploaded,
            label='Company logo',
            max_size_bytes=MAX_COMPANY_LOGO_SIZE_BYTES,
        )
