from django.urls import path

from communications import views as comm_views
from . import candidate_views as views

app_name = 'candidate'

urlpatterns = [
    path('dashboard/', views.dashboard_overview_view, name='dashboard'),
    path('profile/', views.profile_view, name='profile'),
    path('profile/photo/remove/', views.profile_remove_photo_view, name='profile_remove_photo'),
    path('resume/', views.resume_view, name='resume'),
    path('resume/view/', views.resume_file_view, {'download': False}, name='resume_view'),
    path('resume/download/', views.resume_file_view, {'download': True}, name='resume_download'),
    path('resume/delete/', views.resume_delete_view, name='resume_delete'),
    path('skills/', views.skills_education_view, name='skills'),
    path('skills/<int:pk>/edit/', views.skill_edit_view, name='skill_edit'),
    path('skills/<int:pk>/delete/', views.skill_delete_view, name='skill_delete'),
    path('education/<int:pk>/edit/', views.education_edit_view, name='education_edit'),
    path('education/<int:pk>/delete/', views.education_delete_view, name='education_delete'),
    path('experience/', views.experience_view, name='experience'),
    path('experience/<int:pk>/edit/', views.experience_edit_view, name='experience_edit'),
    path('experience/<int:pk>/delete/', views.experience_delete_view, name='experience_delete'),
    path('jobs/', views.job_search_view, name='jobs'),
    path('jobs/<slug:slug>/', views.candidate_job_detail_view, name='job_detail'),
    path('jobs/<slug:slug>/apply/', views.apply_job_view, name='job_apply'),
    path('jobs/<slug:slug>/save/', views.toggle_save_job_view, name='toggle_save_job'),
    path('saved-jobs/', views.saved_jobs_view, name='saved_jobs'),
    path('applications/', views.applications_view, name='applications'),
    path('applications/<int:pk>/', views.application_detail_view, name='application_detail'),
    path('applications/<int:pk>/withdraw/', views.application_withdraw_view, name='application_withdraw'),
    path('applications/<int:pk>/resume/', views.application_resume_view, name='application_resume'),
    path('applications/<int:app_pk>/message/', comm_views.candidate_start_application_conversation_view, name='application_message'),
    path('messages/', comm_views.candidate_messages_list_view, name='messages'),
    path('messages/<int:pk>/', comm_views.candidate_message_detail_view, name='message_detail'),
    path('notifications/', views.notifications_view, name='notifications'),
    path('notifications/<int:pk>/read/', views.notification_mark_read_view, name='notification_read'),
    path('notifications/read-all/', views.notifications_mark_all_read_view, name='notifications_read_all'),
]
