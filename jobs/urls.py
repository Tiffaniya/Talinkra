from django.urls import path
from . import views

app_name = 'jobs'

urlpatterns = [
    path('', views.job_list, name='list'),
    path('<int:pk>/', views.job_detail_by_id, name='detail_by_id'),
    path('<int:pk>/apply/', views.job_apply_by_id, name='apply'),
    path('<int:pk>/report/', views.job_report_view, name='report'),
    path('<slug:slug>/', views.job_detail, name='detail'),
]
