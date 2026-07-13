# scraper/urls.py
from django.urls import path
from .views import GooglePlayScraperView, AppReviewsView, AppPermissionsView, AppSearchView, KeywordSearchView
from .views import keyword_search_and_extraction  # Make sure this is correctly imported
from .views import fetch_app_data
from .views import AppDataView
from .views import fetch_kpis
from .views import ForecastView
from . import views
from .views import LocalizationAPIView
from .views import creative_optimization
from . import views
from . import views
from .views import get_top_apps
from .views import GooglePlayAppsView
from .views import CountryAppsView
from .views import CategoryKeywordsView
from .views import KeywordRelevanceView
from .views import get_keyword_trends
from .views import fetch_app_rankings
from .views import google_suggestions_view
from .views import KeywordDifficultyView
from django.urls import path
from .views import aso_health_api



urlpatterns = [
    path('scrape/', GooglePlayScraperView.as_view(), name='scrape'),
    path('reviews/', AppReviewsView.as_view(), name='app-reviews'),
    path('permissions/', AppPermissionsView.as_view(), name='app-permissions'),
    path('search/', AppSearchView.as_view(), name='app-search'),
    path('keyword-search/', KeywordSearchView.as_view(), name='keyword-search'),
    path('keyword-extraction/', keyword_search_and_extraction, name='keyword_extraction'),
    path('fetch-app-data/', fetch_app_data, name='fetch_app_data'),
    path('app-data/', AppDataView.as_view(), name='app_data'),
    path('fetch-kpis/', fetch_kpis, name='fetch_kpis'),
    path('forecast/', ForecastView.as_view(), name='forecast'),
    path('aso-audit/', views.aso_audit, name='aso_audit'),
    path('localization/', LocalizationAPIView.as_view(), name='localization'),
    path('creative-optimization/', creative_optimization, name='creative-optimization'),
    path('analyze_reviews/', views.analyze_reviews, name='analyze_reviews'),
    path('get_localized_app_data/', views.get_localized_app_data, name='get_localized_app_data'),
    path('top-apps/', get_top_apps, name='top-apps'),
    path('google-play-overall-apps/', GooglePlayAppsView.as_view(), name='google_play_apps'),
    path('apps/<str:country>/', CountryAppsView.as_view(), name='country_apps'),
    path('keywords/<str:category_name>/', CategoryKeywordsView.as_view(), name='category_keywords'),
    path('keyword-relevance/', KeywordRelevanceView, name='keyword-relevance'),
    path('trending/', views.trending_keywords_view, name='trending_keywords'),
    path('keyword-trends/', get_keyword_trends, name='get_keyword_trends'),
    path('fetch-rankings/', fetch_app_rankings, name='fetch_app_rankings'),
    path("suggestions/", google_suggestions_view, name="google_play_suggestions"),
    path('keyword-difficulty/', KeywordDifficultyView, name='keyword_difficulty'),
    path("aso-health/", aso_health_api),

]