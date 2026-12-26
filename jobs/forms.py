from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Job, JobReport


class JobReportForm(forms.ModelForm):
    """Server-validated job report submission form for authenticated users."""

    class Meta:
        model = JobReport
        fields = ['reason', 'details']
        widgets = {
            'reason': forms.Select(attrs={'class': 'form-select tl-input'}),
            'details': forms.Textarea(
                attrs={
                    'class': 'form-control tl-input',
                    'rows': 3,
                    'placeholder': 'Provide specific details explaining why this listing looks suspicious or inappropriate...',
                    'maxlength': 1500,
                }
            ),
        }
        labels = {
            'reason': 'Reason for Reporting',
            'details': 'Additional Details',
        }

    def clean_details(self):
        details = (self.cleaned_data.get('details') or '').strip()
        if len(details) < 10:
            raise ValidationError('Please provide at least 10 characters explaining your report.')
        return details


class EmployerJobForm(forms.ModelForm):
    """Create or edit a job posting owned by an authenticated employer's company."""

    class Meta:
        model = Job
        fields = [
            'title',
            'category',
            'location',
            'work_mode',
            'employment_type',
            'experience_level',
            'salary_min',
            'salary_max',
            'salary_currency',
            'application_deadline',
            'status',
            'required_skills',
            'description',
            'responsibilities',
            'qualifications',
        ]
        widgets = {
            'title': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. Senior Python Django Developer'}
            ),
            'category': forms.Select(attrs={'class': 'form-select tl-input'}),
            'location': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'placeholder': 'e.g. Austin, TX'}
            ),
            'work_mode': forms.Select(attrs={'class': 'form-select tl-input'}),
            'employment_type': forms.Select(attrs={'class': 'form-select tl-input'}),
            'experience_level': forms.Select(attrs={'class': 'form-select tl-input'}),
            'salary_min': forms.NumberInput(
                attrs={'class': 'form-control tl-input', 'min': 0, 'placeholder': 'e.g. 90000'}
            ),
            'salary_max': forms.NumberInput(
                attrs={'class': 'form-control tl-input', 'min': 0, 'placeholder': 'e.g. 125000'}
            ),
            'salary_currency': forms.TextInput(
                attrs={'class': 'form-control tl-input', 'maxlength': 8, 'placeholder': 'USD'}
            ),
            'application_deadline': forms.DateInput(
                attrs={'class': 'form-control tl-input', 'type': 'date'}
            ),
            'status': forms.Select(attrs={'class': 'form-select tl-input'}),
            'required_skills': forms.TextInput(
                attrs={
                    'class': 'form-control tl-input',
                    'placeholder': 'e.g. Python, Django, PostgreSQL, REST APIs',
                }
            ),
            'description': forms.Textarea(
                attrs={
                    'class': 'form-control tl-input',
                    'rows': 5,
                    'placeholder': 'Describe the role, team, and impact...',
                }
            ),
            'responsibilities': forms.Textarea(
                attrs={
                    'class': 'form-control tl-input',
                    'rows': 4,
                    'placeholder': 'List key day-to-day responsibilities...',
                }
            ),
            'qualifications': forms.Textarea(
                attrs={
                    'class': 'form-control tl-input',
                    'rows': 4,
                    'placeholder': 'List required qualifications and experience...',
                }
            ),
        }
        labels = {
            'title': 'Job Title',
            'category': 'Job Category',
            'location': 'Location',
            'work_mode': 'Work Mode',
            'employment_type': 'Employment Type',
            'experience_level': 'Experience Level',
            'salary_min': 'Minimum Salary (Optional)',
            'salary_max': 'Maximum Salary (Optional)',
            'salary_currency': 'Currency',
            'application_deadline': 'Application Deadline (Optional)',
            'status': 'Job Status',
            'required_skills': 'Required Skills (comma-separated)',
            'description': 'Job Description',
            'responsibilities': 'Responsibilities',
            'qualifications': 'Requirements',
        }

    def clean_title(self):
        title = ' '.join((self.cleaned_data.get('title') or '').split())
        if len(title) < 3:
            raise ValidationError('Please enter a descriptive job title (at least 3 characters).')
        return title

    def clean_salary_currency(self):
        currency = (self.cleaned_data.get('salary_currency') or 'USD').strip().upper()
        return currency or 'USD'

    def clean_required_skills(self):
        raw = self.cleaned_data.get('required_skills') or ''
        parts = [' '.join(item.split()) for item in raw.split(',') if item.strip()]
        return ', '.join(parts)

    def clean(self):
        cleaned = super().clean()
        work_mode = cleaned.get('work_mode')
        location = ' '.join((cleaned.get('location') or '').split())
        cleaned['location'] = location

        if work_mode != Job.WorkMode.REMOTE and not location:
            self.add_error('location', 'Location is required for Hybrid and On-site positions.')

        salary_min = cleaned.get('salary_min')
        salary_max = cleaned.get('salary_max')
        if salary_min is not None and salary_max is not None and salary_max < salary_min:
            self.add_error('salary_max', 'Maximum salary must be greater than or equal to minimum salary.')

        deadline = cleaned.get('application_deadline')
        status = cleaned.get('status')
        if deadline and status == Job.Status.PUBLISHED and deadline < timezone.localdate():
            self.add_error(
                'application_deadline',
                'Published jobs cannot have an application deadline in the past.',
            )

        return cleaned
