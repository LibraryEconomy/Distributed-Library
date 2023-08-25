from django.urls import path

from . import views

app_name = 'Items'
urlpatterns = [
    path('', views.ItemListView.as_view(), name='list'),
    path('<int:pk>/', views.ItemDetailView.as_view(), name='detail'),
    path('<int:pk>/create/', views.ItemCreateView.as_view(), name='create'),
    path('<int:pk>/update/', views.ItemUpdateView.as_view(), name='update'),
]
