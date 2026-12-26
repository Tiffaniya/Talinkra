from django.urls import path

from communications import views as comm_views
from jobs import employer_views as job_views
from . import employer_views as views

app_name = 'employer'

urlpatterns = [
    path('dashboard/', views.employer_dashboard_overview_view, name='dashboard'),
    path('jobs/', job_views.employer_jobs_list_view, name='jobs'),
    path('jobs/create/', job_views.employer_job_create_view, name='job_create'),
    path('jobs/<int:pk>/edit/', job_views.employer_job_edit_view, name='job_edit'),
    path('jobs/<int:pk>/delete/', job_views.employer_job_delete_view, name='job_delete'),
    path('jobs/<int:pk>/status/', job_views.employer_job_status_view, name='job_status'),
    path('applications/', job_views.employer_applications_list_view, name='applications'),
    path('applications/<int:pk>/', job_views.employer_application_detail_view, name='application_detail'),
    path('applications/<int:pk>/status/', job_views.employer_application_status_view, name='application_status'),
    path('applications/<int:pk>/resume/', job_views.employer_application_resume_view, name='application_resume'),
    path('applications/<int:app_pk>/message/', comm_views.employer_start_application_conversation_view, name='application_message'),
    path('messages/', comm_views.employer_messages_list_view, name='messages'),
    path('messages/<int:pk>/', comm_views.employer_message_detail_view, name='message_detail'),
    path('notifications/', views.employer_notifications_view, name='notifications'),
    path('notifications/<int:pk>/read/', views.employer_notification_mark_read_view, name='notification_read'),
    path('notifications/read-all/', views.employer_notifications_mark_all_read_view, name='notifications_read_all'),
]
