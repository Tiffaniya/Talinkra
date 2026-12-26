from django.contrib import admin

from .models import AdminAuditLog, PlatformSettings


@admin.register(PlatformSettings)
class PlatformSettingsAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'require_job_approval',
        'require_verified_company_to_publish',
        'allow_job_reporting',
        'allow_candidate_employer_messaging',
        'updated_at',
    )


@admin.register(AdminAuditLog)
class AdminAuditLogAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'actor', 'action_type', 'target_model', 'target_repr')
    list_filter = ('action_type', 'target_model')
    search_fields = ('actor__username', 'target_repr', 'details')
    readonly_fields = (
        'actor',
        'action_type',
        'target_model',
        'target_id',
        'target_repr',
        'details',
        'ip_address',
        'created_at',
    )
