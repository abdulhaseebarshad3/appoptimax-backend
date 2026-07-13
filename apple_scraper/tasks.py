from celery import shared_task
from .models import IOSAppData, IOSAppReview, IOSAppSearchResult, IOSAppPermission, IOSKeywordSearch, IOSForecast, IOSAppDataAudit, IOSAppReviewBatch, IOSAnalyticsReport, AppleKeywordRelevance, AppleTrendingApps
import requests
from .utils import fetch_ios_app_data, fetch_ios_app_reviews, get_language_by_country, analyze_sentiment, extract_keywords, fetch_itunes_app_by_id, compute_kpis, fetch_app_description, extract_keywords_with_scores, fetch_trending_apps, itunes_search_app, parse_app_privacy, infer_permissions_from_description
from django.utils import timezone
from app_store_scraper import AppStore
from prophet import Prophet
import pandas as pd
from datetime import datetime
from googletrans import Translator

@shared_task
def refresh_ios_app_data():
    apps = IOSAppData.objects.all()
    for app in apps:
        try:
            app_data = fetch_ios_app_data(app.app_name)
            if app_data:
                app.data = app_data
                app.last_updated = timezone.now()
                app.save()
        except Exception as e:
            print(f"Error updating app '{app.app_name}': {e}")

@shared_task
def refresh_ios_app_reviews():
    all_entries = IOSAppReview.objects.all()
    for entry in all_entries:
        try:
            new_reviews = fetch_ios_app_reviews(entry.app_name, entry.country)
            if new_reviews:
                entry.reviews = new_reviews
                entry.last_updated = timezone.now()
                entry.save()
        except Exception as e:
            print(f"Failed to update reviews for {entry.app_name} ({entry.country}): {e}")


@shared_task
def refresh_ios_search_results():
    all_entries = IOSAppSearchResult.objects.all()
    for entry in all_entries:
        try:
            url = f"https://itunes.apple.com/search?term={entry.keyword}&entity=software&country={entry.country}"
            response = requests.get(url)
            data = response.json()

            entry.result_data = data
            entry.last_updated = timezone.now()
            entry.save()
        except Exception as e:
            print(f"Failed to refresh {entry.keyword} ({entry.country}): {e}")


# @shared_task
# def refresh_ios_permissions():
#     for obj in IOSAppPermission.objects.all():
#         try:
#             url = f"https://itunes.apple.com/search?term={obj.app_name}&entity=software"
#             response = requests.get(url)
#             data = response.json()
#             if data['resultCount'] > 0:
#                 obj.permissions = ['Internet Access', 'Storage Access']
#                 obj.last_updated = timezone.now()
#                 obj.save()
#         except Exception as e:
#             print(f"Failed to update permissions for {obj.app_name}: {e}")

@shared_task
def refresh_ios_app_permissions():
    """
    Refresh permissions for all stored (app_name, country).
    """
    for row in IOSAppPermission.objects.all():
        try:
            meta = itunes_search_app(row.app_name, country=row.country)
            if not meta:
                continue
            track_view_url = meta.get("trackViewUrl")
            description = meta.get("description", "")

            app_privacy = parse_app_privacy(track_view_url) if track_view_url else {
                "used_to_track": [],
                "linked_to_you": [],
                "not_linked_to_you": [],
            }
            inferred = infer_permissions_from_description(description)

            row.permissions = {
                "app_privacy": app_privacy,
                "inferred_permissions": inferred,
                "source": {
                    "trackViewUrl": track_view_url,
                    "note": "App Privacy parsed from public App Store page; permissions inferred from description (best effort).",
                }
            }
            row.last_updated = timezone.now()
            row.save()
        except Exception as e:
            print(f"[refresh_ios_app_permissions] Failed for {row.app_name} ({row.country}): {e}")
            

@shared_task
def refresh_ios_keyword_search_data():
    for obj in IOSKeywordSearch.objects.all():
        try:
            url = f"https://itunes.apple.com/search?term={obj.keyword}&entity=software&country={obj.country}"
            response = requests.get(url)
            data = response.json()
            if data.get('resultCount', 0) > 0:
                obj.results = data
                obj.last_updated = timezone.now()
                obj.save()
        except Exception as e:
            print(f"Failed to refresh keyword data for {obj.keyword} ({obj.country}): {e}")


@shared_task
def refresh_ios_forecasts():
    for obj in IOSForecast.objects.all():
        try:
            app = AppStore(country="us", app_name=obj.app_name, app_id=obj.app_id)
            app.review()
            if app.reviews:
                total_reviews = len(app.reviews)
            else:
                total_reviews = 0

            # Synthetic data
            days = pd.date_range(end=datetime.now(), periods=100, freq='D')
            synthetic_installs = [total_reviews // 100 + i * 20 for i in range(100)]
            df = pd.DataFrame({'ds': days, 'y': synthetic_installs})

            model = Prophet()
            model.fit(df)
            future = model.make_future_dataframe(periods=30)
            forecast = model.predict(future)
            result = forecast[['ds', 'yhat', 'yhat_lower', 'yhat_upper']].tail(30).rename(columns={
                'yhat': 'Predicted Installs',
                'yhat_lower': 'Lower Bound',
                'yhat_upper': 'Upper Bound'
            }).to_dict(orient='records')

            obj.forecast = result
            obj.last_updated = timezone.now()
            obj.save()

        except Exception as e:
            print(f"Forecast refresh failed for {obj.app_name}: {e}")

@shared_task
def refresh_ios_app_data_audit():
    from datetime import timedelta
    old_entries = IOSAppDataAudit.objects.filter(last_updated__lt=timezone.now() - timedelta(days=15))
    
    for app in old_entries:
        try:
            country = "us"  # fallback default, or store country in model if needed
            language_code = get_language_by_country(country)
            url = f"https://itunes.apple.com/{country}/lookup?id={app.app_id}"
            response = requests.get(url)
            if response.status_code != 200:
                continue
            data = response.json()
            if data["resultCount"] == 0:
                continue
            app_info = data["results"][0]
            description = app_info.get("description", "")
            keywords = extract_keywords(description)

            translator = Translator()
            translated_description = translator.translate(description, dest=language_code).text
            translated_keywords = [translator.translate(k, dest=language_code).text for k in keywords]

            screenshots = app_info.get("screenshotUrls", [])
            total_screenshots = len(screenshots)
            high_quality_count = int(total_screenshots * 0.6)

            sentiment, score = analyze_sentiment(description)

            response_data = {
                "localized_data": {
                    "title": app_info.get("trackName"),
                    "description": translated_description,
                    "summary": app_info.get("trackName"),
                    "installs": app_info.get("userRatingCount", "Not available"),
                    "ratings": app_info.get("userRatingCount", 0),
                    "score": app_info.get("averageUserRating", 0),
                    "screenshots": screenshots,
                    "icon": app_info.get("artworkUrl100"),
                    "content_rating": app_info.get("contentAdvisoryRating", "Not Rated"),
                    "updated": app_info.get("currentVersionReleaseDate"),
                    "version": app_info.get("version"),
                    "size": app_info.get("fileSizeBytes", "Not available"),
                    "developer": app_info.get("artistName"),
                    "currency": app_info.get("currency", "Not specified"),
                    "price": app_info.get("price", "Free")
                },
                "aso_audit": {
                    "keywords": {
                        "keywords_found": translated_keywords,
                        "keyword_count": len(keywords)
                    },
                    "rating_analysis": {
                        "average_rating": app_info.get("averageUserRating", 0),
                        "rating_count": app_info.get("userRatingCount", 0)
                    },
                    "screenshot_quality": {
                        "total_screenshots": total_screenshots,
                        "high_quality": high_quality_count
                    },
                    "review_sentiment": {
                        "sentiment": sentiment,
                        "score": score
                    },
                    "competitor_analysis": {
                        "top_competitors": ["Competitor1", "Competitor2", "Competitor3"],
                        "market_position": "Top 5"
                    }
                }
            }

            app.data = response_data
            app.last_updated = timezone.now()
            app.save()

        except Exception as e:
            print(f"Error refreshing app data for {app.track_id}: {e}")


@shared_task
def refresh_ios_review_batches():
    """
    Refresh cached iOS reviews via Apple RSS.
    """
    for obj in IOSAppReviewBatch.objects.all():
        try:
            raw = fetch_ios_app_reviews(app_id=obj.app_name, country=obj.country)

            # summarize
            reviews_with_sentiment = []
            sentiment_results = []
            for rv in raw:
                content = rv.get("review") or rv.get("content") or ""
                score = rv.get("rating", 0)
                sent = analyze_sentiment(content)
                kw = extract_keywords(content)
                item = {
                    "userName": rv.get("userName", "Unknown User"),
                    "userImage": rv.get("userPhoto"),
                    "content": content,
                    "keywords": kw,
                    "score": score,
                    "date": rv.get("date"),
                    "sentiment": sent,
                    "title": rv.get("title"),
                    "version": rv.get("version"),
                }
                reviews_with_sentiment.append(item)
                sentiment_results.append(item)

            suggestions = []
            positives = [r for r in sentiment_results if r["sentiment"] == "positive"]
            negatives = [r for r in sentiment_results if r["sentiment"] == "negative"]
            all_kw = [k for r in sentiment_results for k in (r.get("keywords") or [])]
            if positives:
                suggestions.append("Your app has received positive feedback! Keep building on what users love.")
            if negatives:
                suggestions.append("Address top pain points from negative reviews to improve retention.")
            if any(k in {"crash", "bug", "freeze", "lag"} for k in all_kw):
                suggestions.append("Users mention crashes/bugs—prioritize stability fixes.")
            if any(k in {"ui", "interface", "design"} for k in all_kw):
                suggestions.append("Consider UI/UX improvements based on feedback.")
            if all_kw:
                suggestions.append(f"Potential keywords from reviews: {', '.join(sorted(set(all_kw))[:10])}")

            obj.reviews = reviews_with_sentiment
            obj.reviews_count = len(reviews_with_sentiment)
            obj.sentiment_analysis = sentiment_results
            obj.suggestions = suggestions
            obj.last_updated = timezone.now()
            obj.save()

        except Exception as e:
            print(f"[refresh_ios_review_batches] Failed for {obj.app_id}/{obj.country}: {e}")


@shared_task
def refresh_ios_analytics_reports():
    """
    Refresh cached analytics for all stored (track_id, country_code).
    """
    for obj in IOSAnalyticsReport.objects.all():
        try:
            app = fetch_itunes_app_by_id(obj.track_id, obj.country_code)
            if not app:
                continue

            payload = {
                "trackName": app.get("trackName"),
                "bundleId": app.get("bundleId"),
                "sellerName": app.get("sellerName"),
                "releaseDate": app.get("releaseDate"),
                "averageUserRating": app.get("averageUserRating"),
                "userRatingCount": app.get("userRatingCount"),
                "description": app.get("description"),
                "formattedPrice": app.get("formattedPrice"),
                "primaryGenreName": app.get("primaryGenreName"),
                "genres": app.get("genres"),
                "version": app.get("version"),
                "price": app.get("formattedPrice"),
                "isFree": app.get("price") == 0 or str(app.get("formattedPrice", "")).lower() == "free",
                **compute_kpis(app),
            }

            obj.app_name = app.get("trackName", obj.app_name)
            obj.data = payload
            obj.last_updated = timezone.now()
            obj.save()
        except Exception as e:
            print(f"[refresh_ios_analytics_reports] Failed for {obj.track_id}/{obj.country_code}: {e}")


@shared_task
def refresh_apple_keyword_relevance():
    """
    Recompute keyword relevance for all stored (keyword, country) pairs.
    """
    for row in AppleKeywordRelevance.objects.all():
        try:
            url = f"https://itunes.apple.com/{row.country}/search"
            params = {"term": row.keyword, "entity": "software", "limit": 20}
            r = requests.get(url, params=params, timeout=20)
            r.raise_for_status()
            results = r.json().get("results", [])

            apps_data = []
            for app in results:
                app_id = app.get("trackId")
                app_title = app.get("trackName") or ""
                description = app.get("description") or fetch_app_description(app_id, row.country)
                kws = extract_keywords_with_scores(description, top_n=10)

                apps_data.append({
                    "app_name": app_title,
                    "app_id": app_id,
                    "keywords": [{"keyword": k, "score": s} for k, s in kws]
                })

            payload = {"apps": apps_data}
            row.data = payload
            row.last_updated = timezone.now()
            row.save()
        except Exception as e:
            print(f"[refresh_apple_keyword_relevance] Failed for {row.keyword} / {row.country}: {e}")


@shared_task
def refresh_trending_apps():
    """
    Refresh all stored trending lists every 15 days (beat schedule).
    Keeps the same limit that was last stored for that country.
    """
    for row in AppleTrendingApps.objects.all():
        try:
            new_list = fetch_trending_apps(row.country_code, limit=row.limit or 200)
            row.data = new_list
            row.last_updated = timezone.now()
            row.save()
        except Exception as e:
            # Log and continue; don't break the whole task
            print(f"[refresh_trending_apps] Failed for {row.country_code}: {e}")