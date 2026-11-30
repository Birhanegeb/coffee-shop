from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('login/', views.DashboardLoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('users/', views.user_list, name='users'),
    path('users/new/', views.user_create, name='user_create'),
    path('users/<int:pk>/toggle/', views.user_toggle_active, name='user_toggle'),
]
