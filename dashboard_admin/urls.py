from django.urls import path

from . import views

app_name = 'admin_dashboard'

urlpatterns = [
    path('', views.overview_view, name='overview'),
    path('users/', views.users_list_view, name='users'),
    path('users/<int:pk>/', views.user_detail_view, name='user_detail'),
    path('users/<int:pk>/toggle-active/', views.user_toggle_active_view, name='user_toggle_active'),
    path('companies/', views.companies_list_view, name='companies'),
    path('companies/<int:pk>/', views.company_detail_view, name='company_detail'),
    path('employer-verification/', views.employer_verification_list_view, name='employer_verification'),
    path(
        'employer-verification/<int:pk>/action/',
        views.employer_verification_action_view,
        name='employer_verification_action',
    ),
    path('jobs/', views.jobs_list_view, name='jobs'),
    path('jobs/<int:pk>/', views.job_detail_view, name='job_detail'),
    path('jobs/<int:pk>/delete/', views.job_delete_view, name='job_delete'),
    path('job-approvals/', views.job_approvals_list_view, name='job_approvals'),
    path('job-approvals/<int:pk>/moderate/', views.job_moderate_view, name='job_moderate'),
    path('reports/', views.reports_list_view, name='reports'),
    path('reports/<int:pk>/', views.report_detail_view, name='report_detail'),
    path('analytics/', views.analytics_view, name='analytics'),
    path('analytics/data/', views.analytics_data_api, name='analytics_data'),
    path('notifications/', views.notifications_view, name='notifications'),
    path('notifications/<int:pk>/read/', views.notification_mark_read_view, name='notification_read'),
    path('notifications/read-all/', views.notifications_mark_all_read_view, name='notifications_read_all'),
    path('settings/', views.settings_view, name='settings'),
]
