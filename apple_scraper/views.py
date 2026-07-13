from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from app_store_scraper import AppStore
import requests
from django.utils import timezone
from .models import IOSAppData, IOSAppReview, IOSAppSearchResult, IOSAppPermission, IOSKeywordSearch, IOSForecast, IOSAppDataAudit, IOSAppReviewBatch, IOSAnalyticsReport, AppleKeywordRelevance, AppleTrendingApps
from .utils import fetch_ios_app_data, fetch_ios_app_reviews, extract_keywords, analyze_sentiment, get_language_by_country, fetch_itunes_app_by_name, fetch_itunes_app_by_id, compute_kpis, fetch_app_description, extract_keywords_with_scores, fetch_trending_apps, itunes_search_app, parse_app_privacy, infer_permissions_from_description
from .utils import _normalize_country, _extract_screenshots_payload, calculate_keyword_difficulty_apple
import json
from django.http import JsonResponse
from django.views import View
from app_store_scraper import AppStore
from collections import Counter, OrderedDict
import logging

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from app_store_scraper import AppStore  # Import for App Store scraping
from datetime import datetime
import pandas as pd
from prophet import Prophet
from app_store_scraper import AppStore

import json
import requests
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

import requests
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
import json
import re
from textblob import TextBlob
from googletrans import Translator

from django.http import JsonResponse
from app_store_scraper import AppStore
from datetime import datetime, timedelta
import re
import nltk
from nltk.corpus import stopwords
from nltk.tokenize import word_tokenize
from collections import Counter

import requests
import json
from django.http import JsonResponse

import re
import string
import requests
from nltk.tokenize import word_tokenize
from nltk.corpus import stopwords
from sklearn.feature_extraction.text import TfidfVectorizer
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from django.http import JsonResponse
import requests

FRESH_DAYS = 15
DEFAULT_COUNTRY = "us"

@api_view(["GET"])
def trending_apps_api(request):
    """
    GET /api/apple-scraper/trending-apps/?country_code=us&limit=200
    - Always read from DB if record is fresh (<= 15 days)
    - If missing/stale/insufficient, fetch from Apple, save, then return DB
    """
    country_code = (request.GET.get("country_code") or "us").lower()
    try:
        limit = int(request.GET.get("limit", 200))
    except Exception:
        limit = 200
    limit = max(1, min(limit, 200))

    # 1) DB-first
    obj = AppleTrendingApps.objects.filter(country_code=country_code).first()
    fresh_cutoff = timezone.now() - timedelta(days=15)

    if obj and obj.last_updated >= fresh_cutoff and len(obj.data) >= min(limit, 1):
        # return exactly 'limit' items (preserving stored order)
        return JsonResponse({"trending_apps": obj.data[:limit]}, status=200)

    # 2) Fetch from Apple if missing/stale/insufficient
    latest = fetch_trending_apps(country_code, limit=limit)

    # Even if Apple returns empty, cache it to avoid hammering; client gets 404 if empty.
    AppleTrendingApps.objects.update_or_create(
        country_code=country_code,
        defaults={
            "limit": limit,
            # store in stable order as received
            "data": latest,
            "last_updated": timezone.now(),
        },
    )

    if not latest:
        return JsonResponse({"error": "No trending apps found."}, status=404)

    # 3) Return from DB to keep behavior consistent
    obj = AppleTrendingApps.objects.get(country_code=country_code)
    return JsonResponse({"trending_apps": obj.data[:limit]}, status=200)



class AppleKeywordRelevanceView(APIView):
    """
    GET /api/apple-scraper/apple-keyword-relevance/?keyword=<kw>&country=<cc>
    - Returns cached result if fresh (<= 15 days)
    - Otherwise:
        * searches iTunes by keyword in the given country
        * fetches descriptions for each app
        * extracts keywords with simple scores
        * stores the result (apps + keywords)
        * returns the stored payload
    """

    def get(self, request, *args, **kwargs):
        keyword = (request.query_params.get("keyword") or "").strip()
        country = (request.query_params.get("country") or "us").lower().strip()

        if not keyword:
            return Response({"error": "Query param 'keyword' is required."},
                            status=status.HTTP_400_BAD_REQUEST)

        # 1) DB first
        cached = AppleKeywordRelevance.objects.filter(
            keyword__iexact=keyword,
            country=country
        ).first()

        if cached and cached.last_updated >= timezone.now() - timedelta(days=15):
            return Response(cached.data, status=status.HTTP_200_OK)

        # 2) Fetch from iTunes Search API
        try:
            url = f"https://itunes.apple.com/{country}/search"
            params = {
                "term": keyword,
                "entity": "software",
                "limit": 20,  # adjust as needed
            }
            r = requests.get(url, params=params, timeout=20)
            r.raise_for_status()
            results = r.json().get("results", [])
        except Exception as e:
            return Response({"error": f"Failed to search iTunes: {e}"},
                            status=status.HTTP_502_BAD_GATEWAY)

        if not results:
            # cache empty result to avoid hammering API repeatedly
            payload = {"apps": []}
            AppleKeywordRelevance.objects.update_or_create(
                keyword=keyword,
                country=country,
                defaults={"data": payload, "last_updated": timezone.now()}
            )
            return Response(payload, status=status.HTTP_200_OK)

        # 3) Build per-app keyword scores
        apps_data = []
        for app in results:
            app_id = app.get("trackId")
            app_title = app.get("trackName") or ""
            # Prefer the result description, fallback to lookup for fuller text
            description = app.get("description") or fetch_app_description(app_id, country)
            kws = extract_keywords_with_scores(description, top_n=10)

            apps_data.append({
                "app_name": app_title,
                "app_id": app_id,
                "keywords": [{"keyword": k, "score": s} for k, s in kws]
            })

        payload = {"apps": apps_data}

        # 4) Save to DB
        AppleKeywordRelevance.objects.update_or_create(
            keyword=keyword,
            country=country,
            defaults={"data": payload, "last_updated": timezone.now()}
        )

        return Response(payload, status=status.HTTP_200_OK)


@api_view(["GET"])
def analyticsandreporting(request):
    """
    GET /api/apple-scraper/analytics-and-reporting/?app_name=whatsapp&country_code=us

    DB-first (fresh if <=15 days). If missing/stale, fetch from iTunes, compute KPIs,
    store in IOSAnalyticsReport, return stored payload.
    """
    app_name = (request.GET.get("app_name") or "").strip()
    country_code = (request.GET.get("country_code") or "").strip().lower()

    if not app_name or not country_code:
        return JsonResponse(
            {"error": "Both app_name and country_code are required."},
            status=400
        )

    # Resolve the app via iTunes first to get canonical trackId (so DB key is stable)
    app_dict = fetch_itunes_app_by_name(app_name, country_code)
    if not app_dict:
        return JsonResponse({"error": "No app found for the given name."}, status=404)

    track_id = app_dict.get("trackId")
    canonical_name = app_dict.get("trackName", app_name)

    # Try DB: (track_id, country_code)
    try:
        report = IOSAnalyticsReport.objects.get(track_id=track_id, country_code=country_code)
        if report.last_updated >= timezone.now() - timedelta(days=15):
            return JsonResponse(report.data, safe=False, status=200)
    except IOSAnalyticsReport.DoesNotExist:
        report = None

    # If stale/missing -> fetch fresh (by id to match exact country storefront)
    fresh_app = fetch_itunes_app_by_id(track_id, country_code)
    if not fresh_app:
        # fallback to previously resolved dict (shouldn’t happen, but be safe)
        fresh_app = app_dict

    # Build analytics payload (original fields + KPIs)
    payload = {
        "trackName": fresh_app.get("trackName"),
        "bundleId": fresh_app.get("bundleId"),
        "sellerName": fresh_app.get("sellerName"),
        "releaseDate": fresh_app.get("releaseDate"),
        "averageUserRating": fresh_app.get("averageUserRating"),
        "userRatingCount": fresh_app.get("userRatingCount"),
        "description": fresh_app.get("description"),
        "formattedPrice": fresh_app.get("formattedPrice"),
        "primaryGenreName": fresh_app.get("primaryGenreName"),
        "genres": fresh_app.get("genres"),
        "version": fresh_app.get("version"),
        "price": fresh_app.get("formattedPrice"),
        "isFree": fresh_app.get("price") == 0 or str(fresh_app.get("formattedPrice", "")).lower() == "free",
        # KPIs:
        **compute_kpis(fresh_app),
    }

    IOSAnalyticsReport.objects.update_or_create(
        track_id=track_id,
        country_code=country_code,
        defaults={
            "app_name": canonical_name,
            "data": payload,
            "last_updated": timezone.now(),
        }
    )

    return JsonResponse(payload, safe=False, status=200)


def _lookup_track_id(app_name: str, country: str) -> int | None:
    """
    Fallback lookup: find app_id (trackId) from iTunes Search API when the client
    doesn’t provide app_id.
    """
    url = f"https://itunes.apple.com/search?term={app_name}&entity=software&country={country.lower()}"
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        data = r.json()
        if data.get("resultCount", 0) > 0:
            return int(data["results"][0]["trackId"])
    except Exception:
        pass
    return None


def _summarize_reviews(reviews: list[dict]) -> tuple[list[dict], list[dict], list[str]]:
    """
    Returns (reviews_with_sentiment, sentiment_results, suggestions)
    """
    reviews_with_sentiment = []
    sentiment_results = []

    for rv in reviews:
        content = rv.get("review") or rv.get("content") or ""
        score = rv.get("rating", 0)
        sentiment = analyze_sentiment(content)
        kw = extract_keywords(content)

        item = {
            "userName": rv.get("userName", "Unknown User"),
            "userImage": rv.get("userPhoto") or rv.get("userImage"),
            "content": content,
            "keywords": kw,
            "score": score,
            "date": rv.get("date") or rv.get("updated") or rv.get("at"),
            "sentiment": sentiment,
        }
        reviews_with_sentiment.append(item)
        # keep a lighter “analysis” list too (could be the same as above)
        sentiment_results.append(item)

    # Suggestions (very simple rules—you can make this smarter)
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
        suggestions.append(
            f"Potential keywords from reviews: {', '.join(sorted(set(all_kw))[:10])}"
        )

    return reviews_with_sentiment, sentiment_results, suggestions


@api_view(["GET"])
def get_reviews(request):
    """
    GET /api/apple-scraper/get_reviews/?country=us&app_id=310633997&app_name=WhatsApp%20Messenger

    Always serve from DB if fresh (<= 15 days). If missing/stale, fetch, store, return.
    """
    country = (request.GET.get("country") or "us").lower()
    app_name = request.GET.get("app_name")
    app_id = request.GET.get("app_id")

    if not app_id and not app_name:
        return JsonResponse({"error": "Provide either app_id or app_name"}, status=400)

    # If app_id missing, try to discover it
    if not app_id and app_name:
        track_id = _lookup_track_id(app_name, country)
        if not track_id:
            return JsonResponse({"error": "Could not resolve app_id from app_name"}, status=404)
        app_id = str(track_id)

    # 1) DB first
    try:
        obj = IOSAppReviewBatch.objects.get(app_id=int(app_id), country=country)
        if obj.last_updated >= timezone.now() - timedelta(days=15):
            return JsonResponse({
                "app_name": obj.app_name,
                "country": obj.country,
                "reviews": obj.reviews,
                "reviews_count": obj.reviews_count,
                "sentiment_analysis": obj.sentiment_analysis,
                "suggestions": obj.suggestions,
                "last_updated": obj.last_updated,
            }, safe=False, status=200)
    except IOSAppReviewBatch.DoesNotExist:
        obj = None

    # 2) Fetch fresh
    # If app_name still missing (only app_id provided), try to get a name for logging/storage prettiness
    if not app_name:
        app_name = app_name or f"app-{app_id}"

    try:
        raw_reviews = fetch_ios_app_reviews(app_name=app_name, country=country)
    except Exception as e:
        return JsonResponse({"error": f"Failed to fetch reviews: {e}"}, status=500)

    # 3) Summarize & store
    reviews_with_sentiment, sentiment_results, suggestions = _summarize_reviews(raw_reviews)

    payload = {
        "app_name": app_name,
        "country": country,
        "reviews": reviews_with_sentiment,
        "reviews_count": len(reviews_with_sentiment),
        "sentiment_analysis": sentiment_results,
        "suggestions": suggestions,
        "last_updated": timezone.now(),
    }

    IOSAppReviewBatch.objects.update_or_create(
        app_id=int(app_id),
        country=country,
        defaults={
            "app_name": app_name,
            "reviews": reviews_with_sentiment,
            "reviews_count": len(reviews_with_sentiment),
            "sentiment_analysis": sentiment_results,
            "suggestions": suggestions,
            "last_updated": timezone.now(),
        }
    )

    return JsonResponse(payload, safe=False, status=200)


@csrf_exempt
def get_app_data(request):
    if request.method == "GET":
        try:
            app_id = request.GET.get("app_id")
            country = request.GET.get("country", "US").upper()

            if not app_id:
                return JsonResponse({"error": "App ID is required."}, status=400)

            # Check DB first
            try:
                obj = IOSAppDataAudit.objects.get(app_id=app_id, country=country)
                if obj.last_updated >= timezone.now() - timezone.timedelta(days=15):
                    return JsonResponse(obj.data, safe=False, status=200)
            except IOSAppDataAudit.DoesNotExist:
                obj = None

            # Fetch from Apple iTunes API
            language_code = get_language_by_country(country)
            url = f"https://itunes.apple.com/{country}/lookup?id={app_id}"
            response = requests.get(url)
            if response.status_code != 200:
                return JsonResponse({"error": "Failed to fetch app data from iTunes API"}, status=response.status_code)

            data = response.json()
            if data["resultCount"] == 0:
                return JsonResponse({"error": "No data found for the specified app and country"}, status=404)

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

            response_data = OrderedDict({
                "localized_data": OrderedDict({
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
                }),
                "aso_audit": OrderedDict({
                    "keywords": OrderedDict({
                        "keywords_found": translated_keywords,
                        "keyword_count": len(keywords)
                    }),
                    "rating_analysis": OrderedDict({
                        "average_rating": app_info.get("averageUserRating", 0),
                        "rating_count": app_info.get("userRatingCount", 0)
                    }),
                    "screenshot_quality": OrderedDict({
                        "total_screenshots": total_screenshots,
                        "high_quality": high_quality_count
                    }),
                    "review_sentiment": OrderedDict({
                        "sentiment": sentiment,
                        "score": score
                    }),
                    "competitor_analysis": OrderedDict({
                        "top_competitors": ["Competitor1", "Competitor2", "Competitor3"],
                        "market_position": "Top 5"
                    })
                })
            })

            IOSAppDataAudit.objects.update_or_create(
                app_id=app_id,
                country=country,
                defaults={
                    'app_name': app_info.get("trackName"),
                    'data': response_data,
                    'last_updated': timezone.now()
                }
            )

            return JsonResponse(response_data, status=200)

        except Exception as e:
            return JsonResponse({"error": str(e)}, status=500)

    return JsonResponse({"error": "Bad Request: Invalid request method."}, status=400)


class ForecastView(APIView):
    def post(self, request):
        app_id = request.data.get('app_id')
        app_name = request.data.get('app_name')

        if not app_id or not app_name:
            return Response({'error': 'Both app_id and app_name are required.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            # 1. Check DB
            try:
                obj = IOSForecast.objects.get(app_id=app_id, app_name__iexact=app_name)
                if obj.last_updated >= timezone.now() - timedelta(days=15):
                    return Response({'forecast': obj.forecast}, status=status.HTTP_200_OK)
            except IOSForecast.DoesNotExist:
                obj = None

            # 2. Fetch & forecast
            app_data = self.get_app_data(app_id, app_name)
            df = self.prepare_forecasting_data(app_data)
            forecast = self.forecast_installs(df)
            forecast_result = forecast[['ds', 'yhat', 'yhat_lower', 'yhat_upper']].tail(30).rename(columns={
                                'ds': 'date',
                                'yhat': 'Predicted Installs',
                                'yhat_lower': 'Lower Bound',
                                'yhat_upper': 'Upper Bound'
                            })
            forecast_result['date'] = forecast_result['date'].dt.strftime('%Y-%m-%d')
            result = forecast_result.to_dict(orient='records')

            # 3. Save to DB
            IOSForecast.objects.update_or_create(
                app_id=app_id,
                app_name=app_name,
                defaults={
                    'forecast': result,
                    'last_updated': timezone.now()
                }
            )

            return Response({'forecast': result}, status=status.HTTP_200_OK)

        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def get_app_data(self, app_id, app_name):
        app = AppStore(country="us", app_name=app_name.lower().replace(" ", "-"), app_id=app_id)
        app.review()
        if app.reviews:
            sample_review = app.reviews[0]
            return {
                'title': app_name,
                'ratings': sample_review.get('rating', 0),
                'reviews': len(app.reviews),
                'score': sample_review.get('rating', 0),
            }
        return {
            'title': app_name,
            'ratings': 0,
            'reviews': 0,
            'score': 0,
        }

    def prepare_forecasting_data(self, app_data):
        total_reviews = app_data['reviews']
        current_date = datetime.now()
        days = pd.date_range(end=current_date, periods=100, freq='D')
        synthetic_installs = [total_reviews // 100 + i * 20 for i in range(100)]
        df = pd.DataFrame({
            'date': days,
            'daily_installs': synthetic_installs
        })
        return df

    def forecast_installs(self, df):
        df.rename(columns={'date': 'ds', 'daily_installs': 'y'}, inplace=True)
        model = Prophet()
        model.fit(df)
        future = model.make_future_dataframe(periods=30)
        forecast = model.predict(future)
        return forecast


@api_view(['GET'])
def search_apps(request):
    keyword = request.GET.get('keyword')
    country = request.GET.get('country', 'us').lower()

    if not keyword:
        return Response({'error': 'Keyword is required.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        # Try fetching from DB
        try:
            result_obj = IOSAppSearchResult.objects.get(keyword__iexact=keyword, country=country)
            if result_obj.last_updated >= timezone.now() - timedelta(days=15):
                return Response(result_obj.result_data, status=status.HTTP_200_OK)
        except IOSAppSearchResult.DoesNotExist:
            result_obj = None

        # Fetch from Apple API if not found or outdated
        url = f"https://itunes.apple.com/search?term={keyword}&entity=software&country={country}"
        response = requests.get(url)
        data = response.json()

        IOSAppSearchResult.objects.update_or_create(
            keyword=keyword,
            country=country,
            defaults={
                "result_data": data,
                "last_updated": timezone.now()
            }
        )

        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def scrape_app_details(request, app_name):
    try:
        # Check for existing and fresh data
        try:
            app_obj = IOSAppData.objects.get(app_name__iexact=app_name)
            if app_obj.last_updated >= timezone.now() - timezone.timedelta(days=15):
                return Response(app_obj.data, status=status.HTTP_200_OK)
        except IOSAppData.DoesNotExist:
            app_obj = None

        # Fetch new data
        app_data = fetch_ios_app_data(app_name)
        if not app_data:
            return Response({'error': 'No app found for the given name.'}, status=status.HTTP_404_NOT_FOUND)

        # Save or update
        IOSAppData.objects.update_or_create(
            track_id=app_data['trackId'],
            defaults={
                'app_name': app_name,
                'data': app_data,
                'last_updated': timezone.now()
            }
        )

        return Response(app_data, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def fetch_app_reviews(request, app_name, country):
    try:
        try:
            app_review_obj = IOSAppReview.objects.get(app_name__iexact=app_name, country__iexact=country)
            if app_review_obj.last_updated >= timezone.now() - timezone.timedelta(days=15):
                return Response(app_review_obj.reviews, status=status.HTTP_200_OK)
        except IOSAppReview.DoesNotExist:
            app_review_obj = None

        # Fetch latest if not found or outdated
        latest_reviews = fetch_ios_app_reviews(app_name, country)
        if not latest_reviews:
            return Response({'error': 'No reviews found for the given app.'}, status=status.HTTP_404_NOT_FOUND)

        IOSAppReview.objects.update_or_create(
            app_name=app_name,
            country=country,
            defaults={
                'reviews': latest_reviews,
                'last_updated': timezone.now()
            }
        )

        return Response(latest_reviews, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_404_NOT_FOUND)



@api_view(["GET"])
def get_app_permissions(request, app_name):
    """
    GET /api/apple-scraper/permissions/<app_name>/?country=us

    Returns real, scrapeable App Privacy labels and best-effort inferred iOS permissions.
    DB-first (<=15 days), otherwise fetches and stores.
    """
    try:
        country = (request.GET.get("country") or "us").lower()

        # 1) DB first
        obj = IOSAppPermission.objects.filter(app_name__iexact=app_name, country=country).first()
        if obj and obj.last_updated >= timezone.now() - timedelta(days=15):
            return Response({"permissions": obj.permissions}, status=status.HTTP_200_OK)

        # 2) Lookup app in iTunes and scrape App Privacy
        meta = itunes_search_app(app_name, country=country)
        if not meta:
            return Response({"error": "No app found for the given name/country."},
                            status=status.HTTP_404_NOT_FOUND)

        track_view_url = meta.get("trackViewUrl")
        description = meta.get("description", "")

        app_privacy = parse_app_privacy(track_view_url) if track_view_url else {
            "used_to_track": [],
            "linked_to_you": [],
            "not_linked_to_you": [],
        }
        inferred = infer_permissions_from_description(description)

        permissions_payload = {
            "app_privacy": app_privacy,
            "inferred_permissions": inferred,
            "source": {
                "trackViewUrl": track_view_url,
                "note": "App Privacy parsed from public App Store page; permissions inferred from description.",
            }
        }

        # 3) Save to DB
        IOSAppPermission.objects.update_or_create(
            app_name=app_name,
            country=country,
            defaults={
                "permissions": permissions_payload,
                "last_updated": timezone.now()
            }
        )

        # 4) Return from DB for consistency
        saved = IOSAppPermission.objects.get(app_name__iexact=app_name, country=country)
        return Response({"permissions": saved.permissions}, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def get_app_keyword_search(request, keyword):
    country = request.query_params.get('country', 'us').lower()

    try:
        # Check database first
        try:
            obj = IOSKeywordSearch.objects.get(keyword__iexact=keyword, country__iexact=country)
            if obj.last_updated >= timezone.now() - timedelta(days=15):
                return Response(obj.results, status=status.HTTP_200_OK)
        except IOSKeywordSearch.DoesNotExist:
            obj = None

        # Fetch from iTunes API
        url = f"https://itunes.apple.com/search?term={keyword}&entity=software&country={country}"
        response = requests.get(url)
        data = response.json()

        if data.get('resultCount', 0) == 0:
            return Response({'error': 'No apps found for this keyword.'}, status=status.HTTP_404_NOT_FOUND)

        # Save or update in DB
        IOSKeywordSearch.objects.update_or_create(
            keyword=keyword,
            country=country,
            defaults={
                'results': data,
                'last_updated': timezone.now()
            }
        )

        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(["GET"])
def apple_apps_screenshots(request):
    keyword = request.GET.get("keyword")
    country = _normalize_country(request.GET.get("country", DEFAULT_COUNTRY))

    if not keyword:
        return Response({"error": "keyword is required"}, status=status.HTTP_400_BAD_REQUEST)

    keyword_clean = keyword.strip()
    fresh_cutoff = timezone.now() - timedelta(days=FRESH_DAYS)

    try:
        cached = IOSAppSearchResult.objects.get(keyword__iexact=keyword_clean, country=country)
        if cached.last_updated and cached.last_updated >= fresh_cutoff:
            payload = _extract_screenshots_payload(cached.result_data or {})
            # If cache is empty screenshots (rare), fall through and refetch
            if payload:
                return Response(payload, status=status.HTTP_200_OK)
    except IOSAppSearchResult.DoesNotExist:
        cached = None

    try:
        term = quote_plus(keyword_clean)
        url = f"https://itunes.apple.com/search?term={term}&entity=software&country={country}&limit=50"
        resp = requests.get(url, timeout=12)

        if resp.status_code != 200:
            fallback_url = f"https://itunes.apple.com/search?term={term}&entity=software&country={DEFAULT_COUNTRY}&limit=50"
            resp = requests.get(fallback_url, timeout=12)
            country = DEFAULT_COUNTRY

        data = resp.json() if resp.content else {"resultCount": 0, "results": []}

        IOSAppSearchResult.objects.update_or_create(
            keyword=keyword_clean,
            country=country,
            defaults={"result_data": data, "last_updated": timezone.now()}
        )

        payload = _extract_screenshots_payload(data)
        return Response(payload, status=status.HTTP_200_OK)

    except Exception:
        try:
            cached_us = IOSAppSearchResult.objects.get(keyword__iexact=keyword_clean, country=DEFAULT_COUNTRY)
            payload = _extract_screenshots_payload(cached_us.result_data or {})
            return Response(payload, status=status.HTTP_200_OK)
        except IOSAppSearchResult.DoesNotExist:
            return Response([], status=status.HTTP_200_OK)


@api_view(["GET"])
def AppleKeywordDifficultyView(request):
    keyword1 = request.query_params.get("keyword")
    keyword2 = request.query_params.get("keyword2")
    country = (request.query_params.get("country") or "US").upper()

    if not keyword1:
        return Response({"error": "At least one keyword is required."}, status=400)

    result1 = calculate_keyword_difficulty_apple(keyword1, country)

    if not keyword2:
        result1["country"] = country
        return Response(result1, status=200)

    result2 = calculate_keyword_difficulty_apple(keyword2, country)
    result1["country"] = country
    result2["country"] = country

    return Response({
        "keyword": result1.get("keyword", keyword1),
        "country": country,
        "difficulty_score": result1.get("difficulty_score", 0),
        "apps_analyzed": result1.get("apps_analyzed", []),
        "comparison": {
            "keyword1": result1,
            "keyword2": result2
        }
    }, status=200)