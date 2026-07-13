web: gunicorn app_description.wsgi
worker: celery -A app_description worker -l info
beat: celery -A app_description beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler
