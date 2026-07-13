from django.urls import path
from .views import scrape_app_details, fetch_app_reviews, search_apps, get_app_permissions, get_app_keyword_search, ForecastView
from .views import apple_apps_screenshots, AppleKeywordDifficultyView
from . import views
from .views import AppleKeywordRelevanceView
from .views import trending_apps_api


urlpatterns = [
    path('scrape/<str:app_name>/', scrape_app_details, name='scrape_app_details'),
    path('reviews/<str:app_name>/<str:country>/', fetch_app_reviews, name='fetch_app_reviews'),
    path('search/', search_apps, name='search_apps'),  # Updated to handle query parameters
    path('permissions/<str:app_name>/', get_app_permissions, name='get_app_permissions'),
    path('keyword-search/<str:keyword>/', get_app_keyword_search, name='get_app_keyword_search'),
    path('forecast-installs/', ForecastView.as_view(), name='forecast_installs'),
    path("get-app-data/", views.get_app_data, name="get_app_data"),
    path('get_reviews/', views.get_reviews, name='get_reviews'),
    path('analytics-and-reporting/', views.analyticsandreporting, name='analyticsandreporting'),
    path('apple-keyword-relevance/', AppleKeywordRelevanceView.as_view(), name='apple_keyword_relevance'),
    path('trending-apps/', trending_apps_api, name='trending_apps_api'),
    path("apple-apps-screenshots/", apple_apps_screenshots, name="apple_apps_screenshots"),
    path("apple-keyword-difficulty/", AppleKeywordDifficultyView, name="apple_keyword_difficulty"),

]