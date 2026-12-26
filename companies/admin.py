from django.contrib import admin
from .models import Company, CompanyVerificationHistory


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'owner',
        'industry',
        'location',
        'company_size',
        'verification_status',
        'is_featured',
        'is_verified',
        'created_at',
    )
    list_filter = ('verification_status', 'is_featured', 'is_verified', 'company_size', 'industry')
    search_fields = ('name', 'industry', 'location', 'owner__username', 'owner__email')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(CompanyVerificationHistory)
class CompanyVerificationHistoryAdmin(admin.ModelAdmin):
    list_display = ('company', 'previous_status', 'new_status', 'reviewed_by', 'created_at')
    list_filter = ('new_status',)
    search_fields = ('company__name', 'notes', 'reason')
