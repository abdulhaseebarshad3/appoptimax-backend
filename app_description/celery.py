import os
from celery import Celery
from celery.schedules import crontab

# Set the default Django settings module for the 'celery' program.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'app_description.settings')

app = Celery('app_description')

# Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
app.config_from_object('django.conf:settings', namespace='CELERY')

# Load task modules from all registered Django app configs.
app.autodiscover_tasks()

# Configure periodic tasks
app.conf.beat_schedule = {
    'update-app-data-every-15-days': {
        'task': 'scraper.tasks.update_app_data',
        'schedule': crontab(day_of_month='*/15', hour=0, minute=0),
    },
    'update-keyword-data-every-15-days': {
        'task': 'scraper.tasks.update_keyword_data',
        'schedule': crontab(day_of_month='*/15', hour=1, minute=0),
    },
    'update-reviews-every-15-days': {
        'task': 'scraper.tasks.update_reviews_data',
        'schedule': crontab(day_of_month='*/15', hour=1, minute=0),  # Runs on 1st and 16th at 1:00 AM
    },
    'app-localization-update-every-15-days': {
        'task': 'scraper.tasks.update_localized_app_data',
        'schedule': crontab(day_of_month='*/15', hour=2, minute=0),  # 2:00 AM on 1st and 16th
    },
    'update-top-apps-every-15-days': {
        'task': 'scraper.tasks.update_top_apps',
        'schedule': crontab(day_of_month='*/15', hour=4, minute=0),
    },
    'update-category-keywords-every-15-days': {
        'task': 'scraper.tasks.update_category_keywords',
        'schedule': crontab(day_of_month='*/15', hour=1, minute=0),
    },
    'app_google_suggestions-every-15-days': {
        'task': 'scraper.tasks.update_google_suggestions',
        'schedule': crontab(day_of_month='*/15', hour=2, minute=0),
    },
    'update-keyword-relevance-every-15-days': {
        'task': 'scraper.tasks.update_keyword_relevance',
        'schedule': crontab(day_of_month='*/15', hour=3, minute=0),
    },
    'update-trending-keywords-every-15-days': {
        'task': 'scraper.tasks.update_trending_keywords',
        'schedule': crontab(day_of_month='*/15', hour=3, minute=0),
    },
    'refresh-google-rankings-every-15-days': {
        'task': 'scraper.tasks.refresh_google_rankings_',
        'schedule': crontab(day_of_month='*/15', hour=2, minute=0),
    },
    'update-ios-appdata-every-15-days': {
        'task': 'apple_scraper.tasks.refresh_ios_app_data',
        'schedule': crontab(day_of_month='*/15', hour=3, minute=0),
    },
    'refresh-ios-search-results-every-15-days': {
        'task': 'apple_scraper.tasks.refresh_ios_search_results',
        'schedule': crontab(day_of_month='*/15', hour=1, minute=0),
    },
    'refresh-ios-permissions-every-15-days': {
        'task': 'apple_scraper.tasks.refresh_ios_app_permissions',
        'schedule': crontab(day_of_month='*/15', hour=2, minute=0),
    },
    'refresh-ios-keyword-search-every-15-days': {
        'task': 'apple_scraper.tasks.refresh_ios_keyword_search_data',
        'schedule': crontab(day_of_month='*/15', hour=3, minute=0),
    },
    'refresh-ios-forecast-every-15-days': {
        'task': 'apple_scraper.tasks.refresh_ios_forecasts',
        'schedule': crontab(day_of_month='*/15', hour=2, minute=0),
    },
    'refresh-ios-new-app-data-every-15-days': {
        'task': 'apple_scraper.tasks.refresh_ios_app_data_audit',
        'schedule': crontab(day_of_month='*/15', hour=3, minute=0),
    },
    'refresh-ios-new-app-data-every-15-days': {
        'task': 'apple_scraper.tasks.refresh_ios_review_batches',
        'schedule': crontab(day_of_month='*/15', hour=4, minute=0),
    },
    'refresh-ios-new-app-data-every-15-days': {
        'task': 'apple_scraper.tasks.refresh_ios_analytics_reports',
        'schedule': crontab(day_of_month='*/15', hour=4, minute=0),
    },
    'refresh-apple-keyword-relevance-every-15-days': {
        'task': 'apple_scraper.tasks.refresh_apple_keyword_relevance',
        'schedule': crontab(day_of_month='*/15', hour=3, minute=0),
    },
    'refresh-apple-trending-apps-every-15-days': {
        'task': 'apple_scraper.tasks.refresh_trending_apps',
        'schedule': crontab(day_of_month="*/15", hour=4, minute=0),
    },
}
