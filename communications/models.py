from django.conf import settings
from django.db import models


class Conversation(models.Model):
    """
    Authorized candidate-employer messaging thread strictly tied to a JobApplication.
    """

    application = models.OneToOneField(
        'jobs.JobApplication',
        on_delete=models.CASCADE,
        related_name='conversation',
    )
    job = models.ForeignKey(
        'jobs.Job',
        on_delete=models.CASCADE,
        related_name='conversations',
    )
    candidate = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='candidate_conversations',
    )
    employer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='employer_conversations',
    )
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-last_message_at', '-created_at']
        indexes = [
            models.Index(fields=['candidate', '-last_message_at'], name='conv_cand_last_idx'),
            models.Index(fields=['employer', '-last_message_at'], name='conv_emp_last_idx'),
        ]

    def __str__(self):
        return f'Conversation #{self.pk}: {self.candidate.username} <-> {self.employer.username} ({self.job.title})'

    def is_participant(self, user) -> bool:
        if not user or not user.is_authenticated:
            return False
        if user.pk == self.candidate_id:
            return True
        # Ensure the employer is still the authorized owner of the job's company.
        return user.pk == self.employer_id and self.job.company.owner_id == user.pk


class DirectMessage(models.Model):
    """Individual private message inside a candidate-employer application conversation."""

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_direct_messages',
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='received_direct_messages',
    )
    body = models.TextField(max_length=2000)
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['created_at', 'id']
        indexes = [
            models.Index(fields=['conversation', 'created_at'], name='dm_conv_created_idx'),
            models.Index(fields=['receiver', 'is_read'], name='dm_recv_read_idx'),
        ]

    def __str__(self):
        return f'Message #{self.pk} from {self.sender.username} to {self.receiver.username}'
