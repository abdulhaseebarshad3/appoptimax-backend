from celery import shared_task
from django.utils import timezone
from datetime import timedelta, datetime
from .models import AppData, AppReview, AppPermission, KeywordData, AppRanking, LocalizedAppData, Platform, CategoryKeyword, GoogleSuggestion, TrendingKeyword
# from google_play_scraper import app, reviews, permissions, search
from .utils import get_language_by_country, analyze_keywords, analyze_ratings, assess_screenshot_quality, analyze_reviews_sentiment, perform_competitor_analysis, get_category_keywords, fetch_playstore_suggestions_with_selenium, COUNTRY_CODE_TO_REGION
from .scraper import GooglePlayScraper
from django.utils.timezone import now
from google_play_scraper import app, search
from django.db import transaction
# import logging

@shared_task
def update_app_data():
    print("Running update_app_data task...")
    scraper = GooglePlayScraper()
    for app in AppData.objects.all():
        try:
            data = scraper.get_app_details(app.package_name)
            for key, value in data.items():
                if hasattr(app, key):
                    setattr(app, key, value)
            app.last_updated = datetime.now()
            app.save()
        except Exception as e:
            print(f"Error updating {app.package_name}: {e}")

@shared_task
def update_keyword_data():
    print("Running update_keyword_data task...")
    scraper = GooglePlayScraper()
    for keyword in KeywordData.objects.all():
        try:
            data = scraper.search_keywords(keyword.keyword)
            keyword.search_volume = data.get('search_volume', keyword.search_volume)
            keyword.last_updated = datetime.now()
            keyword.save()
        except Exception as e:
            print(f"Error updating keyword {keyword.keyword}: {e}")

@shared_task
def update_reviews_data():
    scraper = GooglePlayScraper()
    apps = AppData.objects.filter(platform__name='Android')

    for app in apps:
        try:
            reviews_data = scraper.get_app_reviews(app.package_name)

            for r in reviews_data:
                AppReview.objects.update_or_create(
                    review_id=r['review_id'],
                    app=app,
                    defaults={
                        'user_name': r['user_name'],
                        'user_image': '',
                        'content': r['comment'],
                        'score': r['rating'],
                        'thumbs_up': 0,
                        'review_date': datetime.strptime(r['date'], '%Y-%m-%d') if r['date'] else timezone.now()
                    }
                )
        except Exception as e:
            print(f"Error updating reviews for {app.package_name}: {str(e)}")

@shared_task
def update_keyword_data():
    from .models import KeywordData
    from .scraper import GooglePlayScraper

    scraper = GooglePlayScraper()
    keywords = KeywordData.objects.all()

    for item in keywords:
        try:
            data = scraper.search_keywords(item.keyword)
            competition_str = data.get('competition', 'medium')
            competition_map = {'low': 0.3, 'medium': 0.5, 'high': 0.7}
            competition = competition_map.get(competition_str.lower(), 0.5)

            item.search_volume = data.get('search_volume', 0)
            item.competition = competition
            item.last_updated = timezone.now()
            item.save()
        except Exception as e:
            print(f"Failed to update keyword {item.keyword}: {str(e)}")

@shared_task
def update_localized_app_data():
    print("Running update_localized_app_data task...")
    scraper = GooglePlayScraper()

    platform = Platform.objects.get(name='Android')
    apps = AppData.objects.filter(platform=platform)

    for app in apps:
        localized_entries = LocalizedAppData.objects.filter(app=app)

        for entry in localized_entries:
            try:
                lang = get_language_by_country(entry.country)
                app_info = scraper.get_app_details(app.package_name, country=entry.country, language=lang)

                # Update fields
                entry.title = app_info.get('title')
                entry.description = app_info.get('description')
                entry.summary = app_info.get('summary', '')
                entry.rating = app_info.get('score')
                entry.installs = app_info.get('installs')
                entry.screenshots = app_info.get('screenshots', [])
                entry.icon_url = app_info.get('icon')

                # ASO audit
                entry.aso_keywords = analyze_keywords(entry.description)
                entry.rating_analysis = analyze_ratings(app_info.get("ratings", 0))
                entry.screenshot_quality = assess_screenshot_quality(entry.screenshots)
                entry.review_sentiment = analyze_reviews_sentiment(app_info.get("score", 0))
                entry.competitor_analysis = perform_competitor_analysis(app.package_name, entry.country)

                entry.save()

            except Exception as e:
                print(f"Error updating localization for {app.package_name} ({entry.country}): {e}")


@shared_task
def update_top_apps():
    print("Running update_top_apps task...")
    scraper = GooglePlayScraper()
    platform, _ = Platform.objects.get_or_create(name='Android')
    default_categories = ['COMMUNICATION', 'SOCIAL', 'GAME', 'TOOLS', 'PRODUCTIVITY']

    for category in default_categories:
        try:
            apps = scraper.search_apps(category)
            for app_data in apps[:10]:
                AppData.objects.update_or_create(
                    platform=platform,
                    package_name=app_data.get('package_name'),
                    defaults={
                        'title': app_data.get('title'),
                        'description': app_data.get('description', ''),
                        'developer': app_data.get('developer', ''),
                        'developer_id': app_data.get('developer_id', ''),
                        'genre': app_data.get('category', category),
                        'genre_id': category,
                        'icon': app_data.get('icon', ''),
                        'url': app_data.get('url', ''),
                        'content_rating': app_data.get('content_rating', ''),
                        'size': app_data.get('size', ''),
                        'installs': app_data.get('installs', ''),
                        'min_installs': 0,
                        'max_installs': 0,
                        'score': app_data.get('rating', 0.0),
                        'price': 0.0,
                        'free': True,
                        'currency': 'USD',
                        'price_text': '0',
                        'offers_in_app_purchases': False,
                        'version': app_data.get('version', ''),
                        'updated': timezone.now(),
                        'release_date': timezone.now().date(),
                        'last_updated': timezone.now()
                    }
                )
        except Exception as e:
            print(f"Error updating top apps in category {category}: {e}")

@shared_task
def update_category_keywords():
    platform, _ = Platform.objects.get_or_create(name="Android")
    for entry in CategoryKeyword.objects.filter(platform=platform):
        try:
            new_keywords = get_category_keywords(entry.category_name)
            entry.keywords = new_keywords
            entry.last_updated = timezone.now()
            entry.save()
        except Exception as e:
            print(f"Failed to update category {entry.category_name}: {e}")

@shared_task
def update_google_suggestions():
    print("Running update_playstore_suggestions task...")
    for record in GoogleSuggestion.objects.all():
        new_suggestions = fetch_playstore_suggestions_with_selenium(record.keyword)
        if new_suggestions:
            record.suggestions = new_suggestions
            record.last_updated = timezone.now()
            record.save()


@shared_task
def update_keyword_relevance():
    from scraper.models import KeywordRelevance
    from scraper.utils import fetch_app_description, extract_keywords_with_scores
    for record in KeywordRelevance.objects.all():
        try:
            description = fetch_app_description(record.package_name)
            if description:
                new_keywords = extract_keywords_with_scores(description)
                record.keywords = [{'keyword': k, 'score': float(f'{s:.4f}')} for k, s in new_keywords]
                record.last_updated = timezone.now()
                record.save()
        except Exception as e:
            print(f"Error updating {record.package_name}: {e}")

# @shared_task
# def update_trending_keywords():
#     for country_code, region in COUNTRY_CODE_TO_REGION.items():
#         keywords = get_trending_keywords(region)
#         for kw in keywords:
#             volume = get_keyword_search_volume(kw)
#             TrendingKeyword.objects.update_or_create(
#                 keyword=kw,
#                 country_code=country_code,
#                 defaults={
#                     "search_volume": volume,
#                     "last_updated": timezone.now()
#                 }
#             )

# @shared_task
# def update_trending_keywords():
#     now = timezone.now()
#     for country_code, region in COUNTRY_CODE_TO_REGION.items():
#         try:
#             keywords = get_trending_keywords(region, country_code=country_code)
#             if not keywords:
#                 continue
#             with transaction.atomic():
#                 for kw in keywords:
#                     vol = get_keyword_search_volume(kw)
#                     TrendingKeyword.objects.update_or_create(
#                         keyword=kw,
#                         country_code=country_code,
#                         defaults={
#                             "search_volume": int(vol or 0),
#                             "last_updated": now
#                         }
#                     )
#         except Exception:
#             continue


CATEGORIES_TO_REFRESH = ["games", "communication", "social", "tools", "entertainment"]
COUNTRIES_TO_REFRESH = ["us", "in", "gb", "de", "fr"]

@shared_task
def refresh_google_rankings_():
    platform, _ = Platform.objects.get_or_create(name='Android')
    fresh_cutoff = timezone.now() - timedelta(days=15)

    COUNTRIES = ['us', 'in', 'gb', 'pk', 'de', 'fr']
    CATEGORIES = ['games', 'communication', 'social', 'tools', 'entertainment']

    for country in COUNTRIES:
        for category in CATEGORIES:
            # Only refresh if stale
            any_fresh = AppRanking.objects.filter(
                country=country, category=category, last_updated__gte=fresh_cutoff
            ).exists()
            if any_fresh:
                continue

            q_map = {
                'FREE': f"{category} top free",
                'PAID': f"{category} top paid",
                'GROSSING': f"{category} top grossing",
            }

            with transaction.atomic():
                for rtype, query in q_map.items():
                    results = search(query, country=country) or []
                    AppRanking.objects.filter(country=country, category=category, ranking_type=rtype).delete()

                    rows = []
                    for idx, res in enumerate(results[:100], start=1):
                        app = _get_or_upsert_app(platform, res, category)
                        if not app:
                            continue
                        rows.append(AppRanking(
                            app=app,
                            category=category,
                            country=country,
                            ranking_type=rtype,
                            rank=idx
                        ))
                    if rows:
                        AppRanking.objects.bulk_create(rows)