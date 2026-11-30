from django.urls import path

from . import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.index, name='index'),
    path('products/', views.products, name='products'),
    path('products/new/', views.product_create, name='product_create'),
    path('products/<int:pk>/edit/', views.product_edit, name='product_edit'),
    path('products/<int:pk>/toggle/', views.product_toggle, name='product_toggle'),
    path('products/<int:pk>/delete/', views.product_delete, name='product_delete'),
    path('inventory/', views.inventory, name='inventory'),
    path('inventory/history/', views.inventory_history, name='inventory_history'),
    path('inventory/<int:pk>/refill/', views.inventory_refill, name='inventory_refill'),
    path('inventory/<int:pk>/adjust/', views.inventory_adjust, name='inventory_adjust'),
    path('inventory/<int:pk>/threshold/', views.inventory_threshold, name='inventory_threshold'),
    path('orders/', views.orders, name='orders'),
    path('orders/<int:pk>/', views.order_detail, name='order_detail'),
    path('reports/', views.sales_reports, name='reports'),
]
