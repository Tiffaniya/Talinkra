from django.contrib import admin
from .models import (
    CandidateEducation,
    CandidateExperience,
    CandidateNotification,
    CandidateProfile,
    CandidateSkill,
    UserProfile,
)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'company_name', 'phone_number', 'accepted_terms', 'created_at')
    list_filter = ('role', 'accepted_terms')
    search_fields = ('user__username', 'user__email', 'user__first_name', 'user__last_name', 'company_name')


@admin.register(CandidateProfile)
class CandidateProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'headline', 'location', 'resume_original_name', 'updated_at')
    search_fields = ('user__username', 'user__email', 'headline', 'location')


@admin.register(CandidateSkill)
class CandidateSkillAdmin(admin.ModelAdmin):
    list_display = ('name', 'user', 'proficiency', 'created_at')
    list_filter = ('proficiency',)
    search_fields = ('name', 'user__username')


@admin.register(CandidateEducation)
class CandidateEducationAdmin(admin.ModelAdmin):
    list_display = ('qualification', 'institution', 'field_of_study', 'user', 'start_year', 'end_year')
    search_fields = ('qualification', 'institution', 'field_of_study', 'user__username')


@admin.register(CandidateExperience)
class CandidateExperienceAdmin(admin.ModelAdmin):
    list_display = ('job_title', 'company_name', 'employment_type', 'user', 'start_date', 'end_date', 'is_current')
    list_filter = ('employment_type', 'is_current')
    search_fields = ('job_title', 'company_name', 'user__username')


@admin.register(CandidateNotification)
class CandidateNotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'category', 'notification_type', 'is_read', 'created_at')
    list_filter = ('category', 'notification_type', 'is_read')
    search_fields = ('title', 'message', 'user__username')
