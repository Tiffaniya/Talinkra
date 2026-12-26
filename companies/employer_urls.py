from django.urls import path

from . import employer_views as views

app_name = 'employer_company'

urlpatterns = [
    path('', views.employer_company_detail_view, name='detail'),
    path('register/', views.employer_company_register_view, name='register'),
    path('logo/', views.employer_company_logo_view, name='logo'),
]
