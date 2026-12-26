from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import CandidateProfile, UserProfile


@receiver(post_save, sender=UserProfile)
def ensure_candidate_profile(sender, instance, created, **kwargs):
    """Automatically provision a CandidateProfile whenever a candidate UserProfile is saved."""
    if instance.role == UserProfile.Role.CANDIDATE:
        CandidateProfile.objects.get_or_create(user=instance.user)
