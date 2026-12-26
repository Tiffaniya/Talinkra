from django.contrib import admin
from .models import ApplicationStatusHistory, Job, JobApplication, JobCategory, JobReport, SavedJob


@admin.register(JobCategory)
class JobCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'icon_class', 'display_order', 'is_featured')
    list_editable = ('display_order', 'is_featured')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'company',
        'category',
        'location',
        'work_mode',
        'employment_type',
        'status',
        'moderation_status',
        'application_deadline',
        'is_active',
        'created_at',
    )
    list_filter = (
        'status',
        'moderation_status',
        'work_mode',
        'is_active',
        'is_remote',
        'employment_type',
        'experience_level',
        'category',
    )
    search_fields = ('title', 'company__name', 'location', 'required_skills')
    prepopulated_fields = {'slug': ('title',)}


@admin.register(JobApplication)
class JobApplicationAdmin(admin.ModelAdmin):
    list_display = ('job', 'applicant', 'status', 'resume_original_name', 'created_at', 'updated_at')
    list_filter = ('status',)
    search_fields = ('job__title', 'applicant__username', 'applicant__email')


@admin.register(SavedJob)
class SavedJobAdmin(admin.ModelAdmin):
    list_display = ('job', 'user', 'created_at')
    search_fields = ('job__title', 'user__username')


@admin.register(ApplicationStatusHistory)
class ApplicationStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ('application', 'previous_status', 'new_status', 'changed_by', 'created_at')
    list_filter = ('new_status',)
    search_fields = ('application__job__title', 'application__applicant__username', 'note')


@admin.register(JobReport)
class JobReportAdmin(admin.ModelAdmin):
    list_display = ('id', 'job', 'reporter', 'reason', 'status', 'reviewed_by', 'created_at')
    list_filter = ('status', 'reason')
    search_fields = ('job__title', 'reporter__username', 'details', 'resolution_note')
