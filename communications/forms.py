from django import forms
from django.core.exceptions import ValidationError


class DirectMessageForm(forms.Form):
    """Server-validated direct message form for candidate-employer communication."""

    body = forms.CharField(
        label='Message',
        max_length=2000,
        widget=forms.Textarea(
            attrs={
                'class': 'form-control tl-input',
                'rows': 3,
                'placeholder': 'Write a professional message regarding this application...',
                'maxlength': 2000,
            }
        ),
    )

    def clean_body(self):
        body = (self.cleaned_data.get('body') or '').strip()
        if len(body) < 2:
            raise ValidationError('Please enter a message of at least 2 characters.')
        if len(body) > 2000:
            raise ValidationError('Message cannot exceed 2000 characters.')
        return body
