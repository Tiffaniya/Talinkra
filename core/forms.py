from django import forms

from .models import ContactMessage


class ContactMessageForm(forms.ModelForm):
    """Validated public contact form saved directly to ContactMessage."""

    class Meta:
        model = ContactMessage
        fields = ('full_name', 'email', 'subject', 'message')
        widgets = {
            'full_name': forms.TextInput(
                attrs={
                    'class': 'form-control tl-input',
                    'placeholder': 'Your full name',
                    'autocomplete': 'name',
                }
            ),
            'email': forms.EmailInput(
                attrs={
                    'class': 'form-control tl-input',
                    'placeholder': 'you@example.com',
                    'autocomplete': 'email',
                }
            ),
            'subject': forms.TextInput(
                attrs={
                    'class': 'form-control tl-input',
                    'placeholder': 'How can we help?',
                }
            ),
            'message': forms.Textarea(
                attrs={
                    'class': 'form-control tl-input',
                    'rows': 5,
                    'placeholder': 'Share details about your question, feedback, or support request...',
                }
            ),
        }

    def clean_full_name(self):
        name = (self.cleaned_data.get('full_name') or '').strip()
        if len(name) < 2:
            raise forms.ValidationError('Please enter your full name.')
        return name

    def clean_subject(self):
        subject = (self.cleaned_data.get('subject') or '').strip()
        if len(subject) < 3:
            raise forms.ValidationError('Please provide a clear subject line.')
        return subject

    def clean_message(self):
        body = (self.cleaned_data.get('message') or '').strip()
        if len(body) < 10:
            raise forms.ValidationError('Please enter a message of at least 10 characters.')
        return body
