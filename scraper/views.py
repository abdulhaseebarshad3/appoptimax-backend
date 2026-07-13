from rest_framework.views import APIView
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from django.core.cache import cache
from django.conf import settings
from django.db.models import Q
from datetime import datetime, timedelta
from django.utils import timezone
import time
import logging
import re
import urllib.request
from .serializers import KeywordSearchSerializer, AppDataSerializer
from .models import AppData, AppReview, AppPermission, KeywordData, AppRanking, Platform, AppReviewAnalytics, LocalizedAppData, CategoryKeyword, GoogleSuggestion, KeywordRelevance, TrendingKeyword
from .tasks import update_app_data, update_keyword_data
from .scraper import GooglePlayScraper, AppStoreScraper
from .utils import STOP_WORDS, star_to_sentiment, analyze_keywords, analyze_ratings, assess_screenshot_quality, analyze_reviews_sentiment, perform_competitor_analysis, get_language_by_country, get_category_keywords, fetch_google_suggestions, fetch_playstore_suggestions_with_selenium, extract_keywords_with_scores, fetch_app_description, COUNTRY_CODE_TO_REGION, get_trending_keywords, get_keyword_search_volume, _get_or_upsert_app, _serialize_rank_rows
from .utils import analyze_keywords_old, analyze_ratings_old, assess_screenshot_quality_old, analyze_reviews_sentiment_old, perform_competitor_analysis_old, get_app_data_old
from .utils import calculate_keyword_difficulty_google
import json
from django.db import transaction
from nltk.corpus import stopwords
import pandas as pd
from prophet import Prophet
from pytrends.request import TrendReq
from pytrends.exceptions import TooManyRequestsError
from django.utils.timezone import now
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods, require_GET
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import serializers
import requests
from bs4 import BeautifulSoup
from requests.exceptions import ReadTimeout
from google_play_scraper import app, reviews, permissions, search
from rest_framework.decorators import api_view
from rest_framework.decorators import api_view
from rest_framework.response import Response
from google_play_scraper import search as keyword_search
import re, logging

# scraper/views.py
from rest_framework.decorators import api_view
from rest_framework.response import Response
from google_play_scraper import app as gp_app, reviews as gp_reviews, search as gp_search

from .utils import (
    keyword_optimization_score, ratings_reviews_score,
    creatives_quality_score, localization_score,
    update_frequency_score, competitor_gap_score,
    calculate_overall_score, get_search_volume
)


# @api_view(["GET"])
# def aso_health_api(request):
#     app_id = request.GET.get("app_id")
#     country = request.GET.get("country", "US")

#     if not app_id:
#         return Response({"error": "app_id is required"}, status=400)

#     # 1. Fetch App Data
#     data = gp_app(app_id, lang="en", country=country)

#     # 2. Fetch Reviews
#     reviews_list, _ = gp_reviews(
#         app_id,
#         lang="en",
#         country=country,
#         count=30
#     )
#     review_texts = [r["content"] for r in reviews_list]


#     # 3. Competitors
#     competitors = gp_search(data["title"].split()[0], lang="en", country=country)
#     competitor_titles = [c["title"] for c in competitors]

#     # ---- Compute ASO scores ----
#     parts = {}
#     parts["keyword_optimization"] = keyword_optimization_score(
#         data.get("title", ""),
#         data.get("summary", ""),
#         data.get("description", "")
#     )
#     parts["ratings_reviews"] = ratings_reviews_score(
#         data.get("score", 4.0),
#         review_texts
#     )
#     parts["creatives_quality"] = creatives_quality_score(data.get("screenshots", []))
#     parts["localization"] = localization_score(len(data.get("availableLocales", [])))
#     parts["update_frequency"] = update_frequency_score(data.get("updated", ""))
#     parts["competitor_gap"] = competitor_gap_score(
#         data.get("title", ""),
#         competitor_titles
#     )

#     overall = calculate_overall_score(parts)

#     # ---- Search volume (bonus) ----
#     mv = get_search_volume(data["title"].split()[0], country)

#     return Response({
#         "app_id": app_id,
#         "country": country,
        
#         "title": data.get("title"),
#         "score": data.get("score"),
#         "installs": data.get("installs"),

#         "aso_health": {
#             **parts,
#             "overall_score": overall,
#             "search_volume": mv
#         }
#     })
# ****************************************************************************
@api_view(["GET"])
def aso_health_api(request):
    app_id = request.GET.get("app_id")
    country = (request.GET.get("country") or "US").upper()

    if not app_id:
        return Response({"error": "app_id is required"}, status=status.HTTP_400_BAD_REQUEST)

    # 1. App data from Google Play
    data = gp_app(app_id, lang="en", country=country)

    # 2. Recent reviews (we just need texts)
    reviews_list, _ = gp_reviews(
        app_id,
        lang="en",
        country=country,
        count=30
    )
    review_texts = [r.get("content", "") for r in reviews_list]

    # 3. Competitors from search (same main keyword as app title)
    main_keyword = (data.get("title") or "").split()[0]
    competitors = gp_search(main_keyword, lang="en", country=country, n_hits=10)

    competitor_scores = [
        c.get("score") for c in competitors
        if isinstance(c.get("score"), (int, float))
    ]

    # --------- Compute ASO scores ----------
    parts = {}

    parts["keyword_optimization"] = keyword_optimization_score(
        data.get("title", ""),
        data.get("summary", ""),
        data.get("description", "")
    )

    parts["ratings_reviews"] = ratings_reviews_score(
        data.get("score", 0.0),
        data.get("ratings", 0)  # total ratings count
    )

    parts["creatives_quality"] = creatives_quality_score(
        data.get("screenshots") or []
    )

    parts["localization"] = localization_score(
        len(data.get("availableLocales") or [])
    )

    parts["update_frequency"] = update_frequency_score(
        data.get("updated")
    )

    parts["competitor_gap"] = competitor_gap_score(
        data.get("score", 0.0),
        competitor_scores
    )

    overall = calculate_overall_score(parts)

    # Search volume from Google Trends (rough indicator)
    mv = get_search_volume(main_keyword, country)

    return Response({
        "app_id": app_id,
        "country": country,

        "title": data.get("title"),
        "score": data.get("score"),
        "installs": data.get("installs"),
        "ratings": data.get("ratings"),
        "updated": data.get("updated"),

        "aso_health": {
            **parts,
            "overall_score": overall,
            "search_volume": mv
        }
    })


logger = logging.getLogger(__name__)


@api_view(['GET'])
def KeywordDifficultyView(request):
    keyword1 = request.query_params.get('keyword')
    keyword2 = request.query_params.get('keyword2')  # optional
    country = (request.query_params.get('country') or 'US').upper()

    if not keyword1:
        return Response({'error': 'At least one keyword is required.'}, status=400)

    # Always compute difficulty for the first keyword
    result1 = calculate_keyword_difficulty_google(keyword1, country)

    # Case 1: single keyword (keep old shape)
    if not keyword2:
        # ensure country is uppercase for frontend
        result1['country'] = country
        return Response(result1, status=200)

    # Case 2: compare two keywords
    result2 = calculate_keyword_difficulty_google(keyword2, country)
    result1['country'] = country
    result2['country'] = country

    # Keep old top-level fields so frontend can still use data.keyword / data.country
    return Response({
        "keyword": result1.get("keyword", keyword1),
        "country": country,
        "difficulty_score": result1.get("difficulty_score", 0),
        "apps_analyzed": result1.get("apps_analyzed", []),
        "comparison": {
            "keyword1": result1,
            "keyword2": result2,
        }
    }, status=200)

class GooglePlayScraperView(APIView):
    def get(self, request):
        try:
            package_name = request.query_params.get('package_name')
            if not package_name:
                return Response({'error': 'Package name is required'}, status=status.HTTP_400_BAD_REQUEST)

            # Check if we have fresh data in the database
            app_data = AppData.objects.filter(
                package_name=package_name,
                platform__name='Android',
                last_updated__gte=timezone.now() - timedelta(days=14)
            ).first()

            if not app_data:
                # Get fresh data from API
                scraper = GooglePlayScraper()
                data = scraper.get_app_details(package_name)
                
                # Store in database
                platform, _ = Platform.objects.get_or_create(name='Android')
                app_data, _ = AppData.objects.update_or_create(
                        platform=platform,
                        package_name=package_name,
                        defaults={
                            'title': data.get('title'),
                            'description': data.get('description'),
                            'developer': data.get('developer'),
                            'developer_id': data.get('developer_id'),
                            'genre': data.get('genre'),
                            'genre_id': data.get('genre_id'),
                            'icon': data.get('icon'),
                            'url': data.get('url'),
                            'content_rating': data.get('content_rating'),
                            'size': data.get('size'),
                            'installs': data.get('installs'),
                            'min_installs': data.get('min_installs'),
                            'max_installs': data.get('max_installs'),
                            'score': data.get('score'),
                            'price': data.get('price'),
                            'free': data.get('free'),
                            'currency': data.get('currency'),
                            'price_text': data.get('price_text'),
                            'offers_in_app_purchases': data.get('offers_in_app_purchases'),
                            'version': data.get('version'),
                            'updated': data.get('updated'),
                            'release_date': data.get('release_date'),
                            'last_updated': timezone.now()
                        }
                    )

            return Response({
                'title': app_data.title,
                'description': app_data.description,
                'developer': app_data.developer,
                'developer_id': app_data.developer_id,
                'genre': app_data.genre,
                'genre_id': app_data.genre_id,
                'icon': app_data.icon,
                'url': app_data.url,
                'content_rating': app_data.content_rating,
                'size': app_data.size,
                'installs': app_data.installs,
                'min_installs': app_data.min_installs,
                'max_installs': app_data.max_installs,
                'score': app_data.score,
                'price': app_data.price,
                'free': app_data.free,
                'currency': app_data.currency,
                'price_text': app_data.price_text,
                'offers_in_app_purchases': app_data.offers_in_app_purchases,
                'version': app_data.version,
                'updated': app_data.updated,
                'release_date': app_data.release_date,
                'last_updated': app_data.last_updated
            })
        except Exception as e:
            logger.error(f"Error in GooglePlayScraperView: {str(e)}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class AppStoreScraperView(APIView):
    def get(self, request):
        try:
            app_id = request.query_params.get('app_id')
            if not app_id:
                return Response({'error': 'App ID is required'}, status=status.HTTP_400_BAD_REQUEST)

            # Check if we have fresh data in the database
            app_data = AppData.objects.filter(
                app_id=app_id,
                platform__name='iOS',
                last_updated__gte=timezone.now() - timedelta(days=14)
            ).first()

            if not app_data:
                # Get fresh data from API
                scraper = AppStoreScraper()
                data = scraper.get_app_details(app_id)
                
                # Store in database
                platform, _ = Platform.objects.get_or_create(name='iOS')
                app_data = AppData.objects.create(
                    platform=platform,
                    app_id=app_id,
                    bundle_id=data.get('bundle_id'),
                    title=data.get('title'),
                    description=data.get('description'),
                    developer=data.get('developer'),
                    developer_id=data.get('developer_id'),
                    category=data.get('category'),
                    rating=data.get('rating'),
                    reviews_count=data.get('reviews_count'),
                    price=data.get('price'),
                    size=data.get('size'),
                    updated=data.get('updated'),
                    content_rating=data.get('content_rating'),
                    last_updated=timezone.now()
                )

            return Response(app_data.to_dict())
        except Exception as e:
            logger.error(f"Error in AppStoreScraperView: {str(e)}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class AppReviewsView(APIView):
    def get(self, request, *args, **kwargs):
        try:
            package_name = request.query_params.get('package_name')
            country = request.query_params.get('country', 'US')
            if not package_name:
                return Response({'error': 'Package name is required'}, status=status.HTTP_400_BAD_REQUEST)

            # Get reviews from DB (if recent)
            recent_reviews = AppReview.objects.filter(
                app__package_name=package_name,
                review_date__gte=timezone.now() - timedelta(days=14)
            )

            if not recent_reviews.exists():
                fetched_reviews, _ = reviews(package_name, country=country)
                # print(f"Fetched reviews: {fetched_reviews}")

                if not fetched_reviews:
                    return Response({'error': 'No reviews fetched from Play Store'}, status=status.HTTP_204_NO_CONTENT)

                app_instance = AppData.objects.filter(package_name=package_name).first()
                if not app_instance:
                    return Response({'error': 'App not found in database. Please fetch app details first.'}, status=status.HTTP_404_NOT_FOUND)

                for r in fetched_reviews:
                    AppReview.objects.update_or_create(
                        review_id=r['reviewId'],
                        app=app_instance,
                        defaults={
                            'user_name': r['userName'],
                            'user_image': r['userImage'],
                            'content': r['content'],
                            'score': r['score'],
                            'thumbs_up': r['thumbsUpCount'],
                            'review_date': timezone.make_aware(r['at']) if timezone.is_naive(r['at']) else r['at'],
                        }
                    )

                recent_reviews = AppReview.objects.filter(app__package_name=package_name)

            return Response([{
                'review_id': review.review_id,
                'user_name': review.user_name,
                'user_image': review.user_image,
                'content': review.content,
                'score': review.score,
                'thumbs_up': review.thumbs_up,
                'review_date': review.review_date,
                'created_at': review.created_at
            } for review in recent_reviews], status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Error in AppReviewsView: {str(e)}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class PackageSerializer(serializers.Serializer):
    package_name = serializers.CharField()
    country = serializers.CharField(default='US')

# def permissions(package_name, country='US'):
#     try:
#         url = f"https://play.google.com/store/apps/details?id={package_name}&hl=en"
#         headers = {
#             'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36'
#         }
#         response = requests.get(url, headers=headers)
#         response.raise_for_status()
        
#         # Log the HTML content for debugging
#         logger.info(f"HTML content for {package_name}: {response.text[:500]}...")  # Log first 500 chars
        
#         soup = BeautifulSoup(response.text, 'html.parser')
#         permissions = []
        
#         # Try different selectors for permissions section
#         permission_sections = [
#             soup.find('div', {'class': 'W4P4ne'}),  # New selector
#             soup.find('div', {'class': 'hAyfc'}),  # Old selector
#             soup.find('div', {'class': 'W4P4ne', 'data-g-id': 'permissions'})  # With data attribute
#         ]
        
#         for section in permission_sections:
#             if section:
#                 # Try different selectors for permission elements
#                 permission_elements = section.find_all(['div', 'span'], {'class': ['Ld1pR', 'BgcNfc', 'L2o20d']})
                
#                 for element in permission_elements:
#                     # Get permission name and description
#                     name_element = element.find(['div', 'span'], {'class': ['BgcNfc', 'Ld1pR']})
#                     desc_element = element.find(['div', 'span'], {'class': ['L2o20d']})
                    
#                     if name_element:
#                         permission_name = name_element.text.strip()
#                         description = desc_element.text.strip() if desc_element else ''
                        
#                         # Only add if not already in the list
#                         if not any(p['permission'] == permission_name for p in permissions):
#                             permissions.append({
#                                 'permission': permission_name,
#                                 'description': description
#                             })
        
#         # Log the extracted permissions
#         logger.info(f"Extracted permissions for {package_name}: {permissions}")
        
#         if not permissions:
#             logger.warning(f"No permissions found in HTML for {package_name}")
        
#         return permissions
#     except Exception as e:
#         logger.error(f"Error fetching app permissions: {str(e)}")
#         raise

class AppPermissionsView(APIView):
    def get(self, request, *args, **kwargs):
        try:
            package_name = request.query_params.get('package_name')
            country = request.query_params.get('country', 'US')
            if not package_name:
                return Response({'error': 'Package name is required'}, status=status.HTTP_400_BAD_REQUEST)

            app_instance = AppData.objects.filter(package_name=package_name).first()
            if not app_instance:
                return Response({'error': 'App not found in database. Please fetch app details first.'}, status=status.HTTP_404_NOT_FOUND)

            # Check if permissions exist and are fresh
            recent_permissions = AppPermission.objects.filter(
                app=app_instance,
                fetched_at__gte=timezone.now() - timedelta(days=15)
            )

            if not recent_permissions.exists():
                # Fetch fresh permissions from scraping
                scraped_data = permissions(package_name, country=country)  # Your existing scraper function
                print(f"Fetched permissions: {scraped_data}")

                if not scraped_data:
                    return Response({'error': 'No permission data fetched'}, status=status.HTTP_204_NO_CONTENT)

                # Optional: delete old permissions before update
                # AppPermission.objects.filter(app=app_instance).delete()

                for category, perms in scraped_data.items():
                    for perm in perms:
                        AppPermission.objects.update_or_create(
                            app=app_instance,
                            permission_name=perm,
                            defaults={
                                'category': category,
                                'fetched_at': timezone.now()
                            }
                        )

                # Re-query after storing
                recent_permissions = AppPermission.objects.filter(app=app_instance)

            response_data = [{
                'permission_name': p.permission_name,
                'category': p.category,
                'fetched_at': p.fetched_at
            } for p in recent_permissions]

            return Response(response_data, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Error in AppPermissionsView: {str(e)}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class KeywordSearchView(APIView):
    def post(self, request, *args, **kwargs):
        try:
            serializer = KeywordSearchSerializer(data=request.data)
            if serializer.is_valid():
                keyword = serializer.validated_data['keyword']
                country = serializer.validated_data['country'].lower()

                try:
                    search_results = keyword_search(keyword, country=country)
                    if not search_results:
                        search_results = keyword_search(keyword, country="us")

                    return Response(search_results, status=status.HTTP_200_OK)

                except Exception:
                    fallback_results = keyword_search(keyword, country="us")
                    return Response(fallback_results, status=status.HTTP_200_OK)

            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            logger.error(f"Error in KeywordSearchView: {str(e)}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class AppRankingsView(APIView):
    def get(self, request):
        try:
            package_name = request.query_params.get('package_name')
            if not package_name:
                return Response({'error': 'Package name is required'}, status=status.HTTP_400_BAD_REQUEST)

            # Check if we have fresh data in the database
            rankings = AppRanking.objects.filter(
                app__package_name=package_name,
                last_updated__gte=timezone.now() - timedelta(days=14)
            )

            if not rankings.exists():
                # Get fresh data from API
                scraper = GooglePlayScraper()
                rankings_data = scraper.get_app_rankings(package_name)
                
                # Store in database
                app_data = AppData.objects.get(package_name=package_name)
                for ranking in rankings_data:
                    AppRanking.objects.create(
                        app=app_data,
                        category=ranking.get('category'),
                        rank=ranking.get('rank'),
                        country=ranking.get('country'),
                        last_updated=timezone.now()
                    )
                rankings = AppRanking.objects.filter(app__package_name=package_name)

            return Response([ranking.to_dict() for ranking in rankings])
        except Exception as e:
            logger.error(f"Error in AppRankingsView: {str(e)}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
def analyze_reviews(request):
    package_name = request.query_params.get('package_name')
    if not package_name:
        return Response({'error': 'Package name is required.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        # 1. Check if already analyzed in DB
        analytics = AppReviewAnalytics.objects.filter(
            app__package_name=package_name,
            last_updated__gte=timezone.now() - timedelta(days=14)
        ).first()

        if analytics:
            return Response({
                'sentiment_analysis': analytics.sentiment_analysis,
                'keywords': analytics.keywords,
                'suggestions': analytics.suggestions
            })

        # 2. Fetch reviews from Google Play
        scraper = GooglePlayScraper()
        result = scraper.get_app_reviews(package_name)

        if not result:
            return Response({'error': 'No reviews found.'}, status=404)

        sentiment_results = []
        all_reviews = []
        for r in result:
            sentiment = star_to_sentiment(r['rating'])
            sentiment_results.append({
                'review': r['comment'],
                'date': r['date'],
                'user_name': r['user_name'],
                'profile_photo': '',
                'country': 'Unknown',
                'sentiment': sentiment,
                'score': r['rating']
            })
            all_reviews.append(r['comment'])

        combined_text = " ".join(all_reviews)
        combined_text = re.sub(r'[^a-zA-Z\s]', '', combined_text).lower()
        words = combined_text.split()
        filtered_words = [w for w in words if w not in STOP_WORDS]

        word_freq = {}
        for word in filtered_words:
            word_freq[word] = word_freq.get(word, 0) + 1

        sorted_keywords = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)
        keywords = [word for word, _ in sorted_keywords[:10]]

        suggestions = []
        if any(r['sentiment'] == 'positive' for r in sentiment_results):
            suggestions.append("Your app has received positive feedback!")
        if any(r['sentiment'] == 'negative' for r in sentiment_results):
            suggestions.append("Consider addressing negative feedback.")
        if any(k in ['crash', 'bug'] for k in keywords):
            suggestions.append("Fix reported crashes/bugs.")
        if any(k in ['ui', 'interface'] for k in keywords):
            suggestions.append("Consider UI improvements.")
        suggestions.append(f"Top keywords from your reviews: {', '.join(keywords)}")

        # 3. Save to DB
        platform, _ = Platform.objects.get_or_create(name='Android')
        app = AppData.objects.filter(platform=platform, package_name=package_name).first()
        if not app:
            app_info = scraper.get_app_details(package_name)
            app = AppData.objects.create(
                platform=platform,
                package_name=package_name,
                title=app_info.get('title'),
                description=app_info.get('description'),
                developer=app_info.get('developer'),
                developer_id=app_info.get('developer_id'),
                genre=app_info.get('genre'),
                genre_id=app_info.get('genre_id'),
                icon=app_info.get('icon'),
                url=app_info.get('url'),
                content_rating=app_info.get('content_rating'),
                size=app_info.get('size'),
                installs=app_info.get('installs'),
                min_installs=app_info.get('min_installs'),
                max_installs=app_info.get('max_installs'),
                score=app_info.get('score'),
                price=app_info.get('price'),
                free=app_info.get('free'),
                currency=app_info.get('currency'),
                price_text=app_info.get('price_text'),
                offers_in_app_purchases=app_info.get('offers_in_app_purchases'),
                version=app_info.get('version'),
                updated=app_info.get('updated'),
                release_date=app_info.get('release_date'),
                last_updated=timezone.now()
            )

        AppReviewAnalytics.objects.update_or_create(
            app=app,
            defaults={
                'sentiment_analysis': sentiment_results,
                'keywords': keywords,
                'suggestions': suggestions,
                'last_updated': timezone.now()
            }
        )

        return Response({
            'sentiment_analysis': sentiment_results,
            'keywords': keywords,
            'suggestions': suggestions
        })

    except Exception as e:
        logger.error(f"Error in analyze_reviews: {str(e)}")
        return Response({'error': str(e)}, status=500)

# class AnalyzeReviewsView(APIView):
#     def get(self, request):
#         try:
#             package_name = request.query_params.get('package_name')
#             if not package_name:
#                 return Response({'error': 'Package name is required'}, status=status.HTTP_400_BAD_REQUEST)

#             # Get reviews from database
#             reviews = AppReview.objects.filter(app__package_name=package_name)
#             if not reviews.exists():
#                 return Response({'error': 'No reviews found'}, status=status.HTTP_404_NOT_FOUND)

#             # Analyze reviews
#             analysis = analyze_reviews([review.comment for review in reviews])
#             return Response(analysis)
#         except Exception as e:
#             logger.error(f"Error in AnalyzeReviewsView: {str(e)}")
#             return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class AppSearchView(APIView):
    def get(self, request):
        try:
            query = request.query_params.get('query', '')
            if not query:
                return Response({'error': 'Search query is required'}, status=status.HTTP_400_BAD_REQUEST)

            # Search in database first
            apps = AppData.objects.filter(
                Q(title__icontains=query) |
                Q(description__icontains=query) |
                Q(developer__icontains=query)
            ).select_related('platform')

            if not apps.exists():
                # If no results in database, search using API
                scraper = GooglePlayScraper()
                search_results = scraper.search_apps(query)
                
                # Store results in database
                for app_data in search_results:
                    platform, _ = Platform.objects.get_or_create(name='Android')
                    AppData.objects.create(
                        platform=platform,
                        package_name=app_data.get('package_name'),
                        title=app_data.get('title'),
                        description=app_data.get('description'),
                        developer=app_data.get('developer'),
                        developer_id=app_data.get('developer_id'),
                        genre=app_data.get('genre'),
                        genre_id=app_data.get('genre_id'),
                        icon=app_data.get('icon'),
                        url=app_data.get('url'),
                        content_rating=app_data.get('content_rating'),
                        size=app_data.get('size'),
                        installs=app_data.get('installs'),
                        min_installs=app_data.get('min_installs'),
                        max_installs=app_data.get('max_installs'),
                        score=app_data.get('score'),
                        price=app_data.get('price'),
                        free=app_data.get('free'),
                        currency=app_data.get('currency'),
                        price_text=app_data.get('price_text'),
                        offers_in_app_purchases=app_data.get('offers_in_app_purchases'),
                        version=app_data.get('version'),
                        updated=app_data.get('updated'),
                        release_date=app_data.get('release_date'),
                        last_updated=timezone.now()
                    )
                
                apps = AppData.objects.filter(
                    Q(title__icontains=query) |
                    Q(description__icontains=query) |
                    Q(developer__icontains=query)
                ).select_related('platform')

            return Response([{
                'package_name': app.package_name,
                'title': app.title,
                'description': app.description,
                'developer': app.developer,
                'genre': app.genre,
                'genre_id': app.genre_id,
                'rating': app.score,
                'installs': app.installs,
                'price': app.price,
                'platform': app.platform.name,
                'last_updated': app.last_updated
            } for app in apps])
        except Exception as e:
            logger.error(f"Error in AppSearchView: {str(e)}")
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@require_http_methods(["GET"])
def keyword_search_and_extraction(request):
    try:
        keyword = request.GET.get('keyword')
        if not keyword:
            return JsonResponse({'error': 'Keyword is required'}, status=400)
        
        scraper = GooglePlayScraper()
        data = scraper.search_keywords(keyword)
        return JsonResponse(data)
    except Exception as e:
        logger.error(f"Error in keyword_search_and_extraction: {str(e)}")
        return JsonResponse({'error': str(e)}, status=500)

@require_http_methods(["GET"])
def fetch_app_data(request):
    try:
        package_name = request.GET.get('package_name')
        if not package_name:
            return JsonResponse({'error': 'Package name is required'}, status=400)

        platform, _ = Platform.objects.get_or_create(name='Android')

        # Check for fresh data (within 15 days)
        app_data = AppData.objects.filter(
            package_name=package_name,
            platform=platform,
            last_updated__gte=timezone.now() - timedelta(days=15)
        ).first()

        # If not in DB or outdated, fetch from scraper and save
        if not app_data:
            scraper = GooglePlayScraper()
            data = scraper.get_app_details(package_name)

            app_data, _ = AppData.objects.update_or_create(
                package_name=package_name,
                platform=platform,
                defaults={
                    'title': data.get('title'),
                    'description': data.get('description'),
                    'developer': data.get('developer'),
                    'developer_id': data.get('developer_id'),
                    'genre': data.get('genre'),
                    'genre_id': data.get('genre_id'),
                    'icon': data.get('icon'),
                    'url': data.get('url'),
                    'content_rating': data.get('content_rating'),
                    'size': data.get('size'),
                    'installs': data.get('installs'),
                    'min_installs': data.get('min_installs'),
                    'max_installs': data.get('max_installs'),
                    'score': data.get('score'),
                    'price': data.get('price'),
                    'free': data.get('free'),
                    'currency': data.get('currency'),
                    'price_text': data.get('price_text'),
                    'offers_in_app_purchases': data.get('offers_in_app_purchases'),
                    'version': data.get('version'),
                    'updated': data.get('updated'),
                    'release_date': data.get('release_date'),
                    'last_updated': timezone.now()
                }
            )
        return JsonResponse(app_data.to_dict(), status=200)
    except Exception as e:
        logger.error(f"Error in fetch_app_data: {str(e)}")
        return JsonResponse({'error': str(e)}, status=500)

class AppDataView(APIView):
    def post(self, request):
        serializer = AppDataSerializer(data=request.data)
        if serializer.is_valid():
            package_name = serializer.validated_data['package_name']
            country = serializer.validated_data['country']
            
            # If package name is not in 'com.' format, perform a search
            if not package_name.startswith('com.'):
                search_results = search(package_name, num_results=5, country=country)  # Search for apps
                apps_data = []
                if search_results:
                    for result in search_results:
                        package_name = result['appId']
                        installs, uninstall_rate, rating, review_count = get_app_data_old(package_name)
                        
                        # Predict monthly and yearly uninstall rates
                        monthly_uninstall_rate = uninstall_rate * 30  # Assuming daily rate, multiplied by 30
                        yearly_uninstall_rate = uninstall_rate * 365  # Assuming daily rate, multiplied by 365
                        
                        app_info = {
                            'App Name': result['title'],
                            'Total Installs': installs,
                            'Estimated Uninstall Rate (rough)': uninstall_rate,
                            'Monthly Estimated Uninstall Rate': monthly_uninstall_rate,
                            'Yearly Estimated Uninstall Rate': yearly_uninstall_rate,
                            'Average Rating': rating,
                            'Total Reviews': review_count,
                        }
                        apps_data.append(app_info)
                    return Response(apps_data, status=status.HTTP_200_OK)
                else:
                    return Response({"error": "No results found."}, status=status.HTTP_404_NOT_FOUND)
            else:
                # Get app data for a specific package name
                installs, uninstall_rate, rating, review_count = get_app_data_old(package_name)
                
                if installs and uninstall_rate is not None:
                    # Predict monthly and yearly uninstall rates
                    monthly_uninstall_rate = uninstall_rate * 30  # Assuming daily rate, multiplied by 30
                    yearly_uninstall_rate = uninstall_rate * 365  # Assuming daily rate, multiplied by 365
                    
                    app_info = {
                        'Total Installs': installs,
                        'Estimated Uninstall Rate (rough)': uninstall_rate,
                        'Monthly Estimated Uninstall Rate': monthly_uninstall_rate,
                        'Yearly Estimated Uninstall Rate': yearly_uninstall_rate,
                        'Average Rating': rating,
                        'Total Reviews': review_count,
                    }
                    return Response(app_info, status=status.HTTP_200_OK)
                else:
                    return Response({"error": "Failed to retrieve app data."}, status=status.HTTP_404_NOT_FOUND)
        else:
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class KPICalculator:
    def __init__(self, package_name):
        self.package_name = package_name
        self.app_data = self.get_app_data()

    def get_app_data(self):
        try:
            app_data = app(self.package_name)
            return app_data if isinstance(app_data, dict) else None
        except Exception as e:
            print(f"Error fetching app data: {e}")
            return None

    def calculate_installs(self):
        installs_str = self.app_data.get('installs', '0')
        installs_str = installs_str.replace('+', '').replace(',', '').strip()  # Remove '+' and ','

        if "M" in installs_str:
            return int(float(installs_str.replace("M", "").strip()) * 1_000_000)
        elif "K" in installs_str:
            return int(float(installs_str.replace("K", "").strip()) * 1_000)
        else:
            return int(installs_str)

    def daily_active_users(self):
        installs = self.calculate_installs()
        return int(installs * 0.05)  # Assuming 5% are daily active users

    def monthly_active_users(self):
        installs = self.calculate_installs()
        return int(installs * 0.20)  # Assuming 20% are monthly active users

    def retention_rate(self):
        return 70  # Placeholder assumption for retention rate (in %)

    def churn_rate(self):
        return 100 - self.retention_rate()

    def average_session_duration(self):
        return 10  # Placeholder for average session duration (in minutes)

    def user_acquisition_cost(self):
        return 2.5  # Placeholder cost per user

    def lifetime_value(self):
        score = self.app_data.get('score', 0)
        return round(score * 10, 2)  # Placeholder lifetime value derived from rating

    def average_revenue_per_user(self):
        ltv = self.lifetime_value()
        retention_rate = self.retention_rate()
        return round(ltv * (retention_rate / 100), 2)

    def get_kpis(self):
        return {
            'daily_active_users': self.daily_active_users(),
            'monthly_active_users': self.monthly_active_users(),
            'retention_rate': self.retention_rate(),
            'churn_rate': self.churn_rate(),
            'avg_session_duration': self.average_session_duration(),
            'user_acquisition_cost': self.user_acquisition_cost(),
            'lifetime_value': self.lifetime_value(),
            'average_revenue_per_user': self.average_revenue_per_user(),
            'total_reviews': self.app_data.get('reviews', 0),
            'average_score': self.app_data.get('score', 0)
        }

@api_view(['POST'])
def fetch_kpis(request):
    package_name = request.data.get('package_name')

    if not package_name:
        return Response({'error': 'Please provide a valid package name'}, status=status.HTTP_400_BAD_REQUEST)

    calculator = KPICalculator(package_name)

    if calculator.app_data is None:
        return Response({'error': 'Unable to fetch app data for the provided package name'}, status=status.HTTP_404_NOT_FOUND)

    kpis = calculator.get_kpis()
    return Response(kpis, status=status.HTTP_200_OK)

class ForecastView(APIView):
    def get(self, request):
        package_name = request.query_params.get('package_name')
        if not package_name:
            return Response({'error': 'Package name is required.'}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            platform, _ = Platform.objects.get_or_create(name='Android')
            app_data = AppData.objects.filter(platform=platform, package_name=package_name).first()

            # If no data, fetch from scraper
            if not app_data:
                scraper = GooglePlayScraper()
                data = scraper.get_app_details(package_name)
                app_data = AppData.objects.create(
                    platform=platform,
                    package_name=package_name,
                    title=data['title'],
                    description=data['description'],
                    developer=data['developer'],
                    developer_id=data['developer_id'],
                    genre=data['genre'],
                    genre_id=data['genre_id'],
                    icon=data['icon'],
                    url=data['url'],
                    content_rating=data['content_rating'],
                    size=data['size'],
                    installs=data['installs'],
                    min_installs=data['min_installs'],
                    max_installs=data['max_installs'],
                    score=data['score'],
                    price=data['price'],
                    free=data['free'],
                    currency=data['currency'],
                    price_text=data['price_text'],
                    offers_in_app_purchases=data['offers_in_app_purchases'],
                    version=data['version'],
                    updated=data['updated'],
                    release_date=data['release_date'],
                    last_updated=now()
                )

            # Clean install number
            installs_str = app_data.installs.replace(',', '').replace('+', '')
            total_installs = int(installs_str) if installs_str.isdigit() else 1000000

            # Create synthetic historical data (make sure tz is removed)
            days = pd.date_range(end=datetime.now(), periods=100, freq='D', tz=None)
            days = days.tz_localize(None)  # <--- remove timezone explicitly
            synthetic_installs = [total_installs // 100 + i * 50 for i in range(100)]
            df = pd.DataFrame({
                'ds': days,
                'y': synthetic_installs
            })

            # Forecast with Prophet
            model = Prophet()
            model.fit(df)
            future = model.make_future_dataframe(periods=30)
            future['ds'] = future['ds'].dt.tz_localize(None)  # <--- ensure no tz
            forecast = model.predict(future)

            result = forecast[['ds', 'yhat', 'yhat_lower', 'yhat_upper']].tail(30).rename(columns={
                'yhat': 'Predicted Installs',
                'yhat_lower': 'Lower Bound',
                'yhat_upper': 'Upper Bound'
            }).to_dict(orient='records')

            return Response({'forecast': result}, status=status.HTTP_200_OK)

        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@csrf_exempt
def aso_audit(request):
    if request.method == 'POST':
        try:
            # Load package name from the request body
            data = json.loads(request.body)
            package_name = data.get('package_name')

            # Validate the package name
            if not package_name:
                return JsonResponse({"error": "Package name is required"}, status=400)

            # Scrape app details from Google Play Store
            app_data = app(package_name)

            # ASO Audit Data (you can add more fields based on your needs)
            aso_audit_data = {
                "title": app_data.get('title'),
                "summary": app_data.get('summary'),
                "installs": app_data.get('installs'),
                "rating": app_data.get('score'),
                "ratings_count": app_data.get('ratings'),
                "reviews_count": app_data.get('reviews'),
                "developer": app_data.get('developer'),
                "genre": app_data.get('genre'),
                "updated": app_data.get('updated'),
                "description": app_data.get('description'),
                "icon_url": app_data.get('icon'),
                "screenshots": app_data.get('screenshots')[:5],  # Limit screenshots
            }

            return JsonResponse(aso_audit_data, status=200)

        except Exception as e:
            return JsonResponse({"error": str(e)}, status=500)
    else:
        return JsonResponse({"error": "Method not allowed"}, status=405)

class LocalizationAPIView(APIView):
    def get(self, request):
        package_name = request.query_params.get("package_name")

        if not package_name:
            return Response({"error": "Package name is required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            platform, _ = Platform.objects.get_or_create(name="Android")
            app_data = AppData.objects.filter(platform=platform, package_name=package_name).first()
            app_data_screenshot = app(package_name)

            # If not in DB, scrape and save first
            if not app_data:
                scraper = GooglePlayScraper()
                data = scraper.get_app_details(package_name)

                app_data = AppData.objects.create(
                    platform=platform,
                    package_name=package_name,
                    title=data.get('title'),
                    description=data.get('description'),
                    developer=data.get('developer'),
                    developer_id=data.get('developer_id'),
                    genre=data.get('genre'),
                    genre_id=data.get('genre_id'),
                    icon=data.get('icon'),
                    url=data.get('url'),
                    content_rating=data.get('content_rating'),
                    size=data.get('size'),
                    installs=data.get('installs'),
                    min_installs=data.get('min_installs'),
                    max_installs=data.get('max_installs'),
                    score=data.get('score'),
                    price=data.get('price'),
                    free=data.get('free'),
                    currency=data.get('currency'),
                    price_text=data.get('price_text'),
                    offers_in_app_purchases=data.get('offers_in_app_purchases'),
                    version=data.get('version'),
                    updated=data.get('updated'),
                    release_date=data.get('release_date'),
                    last_updated=now()
                )

            # Return localization-related fields
            response_data = {
                "title": app_data.title,
                "description": app_data.description,
                "installs": app_data.installs,
                "rating": app_data.score,
                "developer": app_data.developer,
                "genre": app_data.genre,
                "icon_url": app_data.icon,
                "screenshots": app_data_screenshot.get("screenshots"),
            }

            return Response(response_data)

        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
def creative_optimization(request):
    package_name = request.query_params.get('package_name')

    if not package_name:
        return Response({"error": "Package name is required."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        # Try to get data from DB (if updated within 15 days)
        app_data = AppData.objects.filter(
            package_name=package_name,
            platform__name='Android',
            last_updated__gte=now() - timedelta(days=14)
        ).first()

        # If not found or outdated, scrape and save
        if not app_data:
            scraper = GooglePlayScraper()
            data = scraper.get_app_details(package_name)

            platform, _ = Platform.objects.get_or_create(name='Android')

            app_data, _ = AppData.objects.update_or_create(
                platform=platform,
                package_name=package_name,
                defaults={
                    'title': data.get('title'),
                    'description': data.get('description'),
                    'developer': data.get('developer'),
                    'developer_id': data.get('developer_id'),
                    'genre': data.get('genre'),
                    'genre_id': data.get('genre_id'),
                    'icon': data.get('icon'),
                    'url': data.get('url'),
                    'content_rating': data.get('content_rating'),
                    'size': data.get('size'),
                    'installs': data.get('installs'),
                    'min_installs': data.get('min_installs'),
                    'max_installs': data.get('max_installs'),
                    'score': data.get('score'),
                    'price': data.get('price'),
                    'free': data.get('free'),
                    'currency': data.get('currency'),
                    'price_text': data.get('price_text'),
                    'offers_in_app_purchases': data.get('offers_in_app_purchases'),
                    'version': data.get('version'),
                    'updated': data.get('updated'),
                    'release_date': data.get('release_date'),
                    'last_updated': now()
                }
            )

        # Return creative optimization response
        response_data = {
            "title": app_data.title,
            "description": app_data.description,
            "icon_url": app_data.icon,
            "rating": app_data.score,
            "installs": app_data.installs,
            "developer": app_data.developer,
            "genre": app_data.genre,
        }

        return Response(response_data, status=status.HTTP_200_OK)

    except Exception as e:
        logger.error(f"Error in creative_optimization: {str(e)}")
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
def get_top_apps(request):
    category = request.GET.get('category', 'COMMUNICATION')
    count = int(request.GET.get('count', 10))

    try:
        platform, _ = Platform.objects.get_or_create(name='Android')
        scraper = GooglePlayScraper()

        # Step 1: Query apps from DB
        apps_in_db = AppData.objects.filter(
            platform=platform,
            genre_id__iexact=category,
            last_updated__gte=timezone.now() - timedelta(days=14)
        ).order_by('-score', '-installs')

        # Step 2: Fetch missing apps if not enough in DB
        if apps_in_db.count() < count:
            needed = count - apps_in_db.count()
            fetched_apps = scraper.search_apps(category)

            for app_data in fetched_apps:
                # Prevent duplicate entries
                if AppData.objects.filter(platform=platform, package_name=app_data.get('package_name')).exists():
                    continue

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

                # Stop once we fetch enough
                if AppData.objects.filter(platform=platform, genre_id__iexact=category).count() >= count:
                    break

        # Step 3: Return from DB only
        final_apps = AppData.objects.filter(
            platform=platform,
            genre_id__iexact=category
        ).order_by('-score', '-installs')[:count]

        return Response([{
            'title': app.title,
            'package_name': app.package_name,
            'developer': app.developer,
            'genre': app.genre,
            'icon': app.icon,
            'score': app.score,
            'installs': app.installs,
            'url': app.url,
            'last_updated': app.last_updated
        } for app in final_apps], status=status.HTTP_200_OK)

    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class GooglePlayAppsView(APIView):
    def get(self, request):
        url = "https://play.google.com/store/apps"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/107.0.0.0 Safari/537.36"
            )
        }

        response = requests.get(url, headers=headers)
        if response.status_code != 200:
            return Response(
                {"error": "Failed to retrieve data"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        soup = BeautifulSoup(response.text, "html.parser")
        results = []

        # Extract apps
        for section in soup.select("section"):
            for app in section.select(".ULeU3b"):
                # Safely retrieve elements
                app_name_element = app.select_one(".Epkrse")
                rating_element = app.select_one(".LrNMN")
                installs_element = app.select_one("div.hAyfc span:nth-of-type(3)")
                thumbnail_element = app.select_one(".TjRVLb img")
                link_element = app.find("a")

                # Parse data safely
                app_name = app_name_element.get_text() if app_name_element else "N/A"
                rating_text = (
                    rating_element.get_text().replace("star", "").strip()
                    if rating_element
                    else "N/A"
                )
                installs_text = installs_element.get_text().strip() if installs_element else "N/A"
                thumbnail = thumbnail_element["src"] if thumbnail_element else "N/A"
                link = (
                    f"https://play.google.com{link_element['href']}"
                    if link_element
                    else "N/A"
                )

                try:
                    rating = float(rating_text) if rating_text != "N/A" else None
                except ValueError:
                    rating = None

                # Append to results
                results.append({
                    "app_name": app_name,
                    "rating": rating,
                    "thumbnail": thumbnail,
                    "link": link,
                    "installs": installs_text,
                    "icon": thumbnail,  # Assuming thumbnail and icon are the same
                })

        return Response({"results": results}, status=status.HTTP_200_OK)

class CountryAppsView(APIView):
    def get(self, request, country):
        url = f"https://play.google.com/store/apps?gl={country.upper()}"  # Ensure uppercase country code
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/107.0.0.0 Safari/537.36"
            )
        }

        try:
            response = requests.get(url, headers=headers)
            response.raise_for_status()
        except requests.RequestException as e:
            return Response({"error": f"Failed to retrieve data: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        soup = BeautifulSoup(response.text, "html.parser")
        results = []

        for section in soup.select("section"):
            for app in section.select(".ULeU3b"):
                app_name_el = app.select_one(".Epkrse")
                rating_el = app.select_one(".LrNMN")
                installs_el = app.select_one("div.hAyfc span:nth-of-type(3)")
                thumbnail_el = app.select_one(".TjRVLb img")
                link_el = app.find("a")

                app_name = app_name_el.get_text(strip=True) if app_name_el else "N/A"
                rating_text = rating_el.get_text(strip=True).replace("star", "") if rating_el else "N/A"
                installs = installs_el.get_text(strip=True) if installs_el else "N/A"
                thumbnail = thumbnail_el.get("src") if thumbnail_el else "N/A"
                link = f"https://play.google.com{link_el['href']}" if link_el else "N/A"

                try:
                    rating = float(rating_text) if rating_text != "N/A" else None
                except ValueError:
                    rating = None

                results.append({
                    "app_name": app_name,
                    "rating": rating,
                    "thumbnail": thumbnail,
                    "link": link,
                    "installs": installs,
                    "icon": thumbnail
                })

        return Response({"results": results}, status=status.HTTP_200_OK)


class CategoryKeywordsView(APIView):
    def get(self, request, category_name):
        try:
            platform, _ = Platform.objects.get_or_create(name="Android")

            keyword_obj = CategoryKeyword.objects.filter(
                platform=platform,
                category_name__iexact=category_name,
                last_updated__gte=timezone.now() - timedelta(days=14)
            ).first()

            if not keyword_obj:
                keywords = get_category_keywords(category_name)
                keyword_obj, _ = CategoryKeyword.objects.update_or_create(
                    platform=platform,
                    category_name=category_name,
                    defaults={
                        'keywords': keywords,
                        'last_updated': timezone.now()
                    }
                )

            return Response({
                "category": keyword_obj.category_name,
                "keywords": keyword_obj.keywords,
                "last_updated": keyword_obj.last_updated
            })

        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

@api_view(['GET'])
def KeywordRelevanceView(request):
    keyword = request.query_params.get('keyword')
    # store country in DB as given (e.g. 'DE'), default 'US'
    country = (request.query_params.get('country') or 'US').upper()

    if not keyword:
        return Response({'error': 'Keyword is required.'}, status=400)

    try:
        platform, _ = Platform.objects.get_or_create(name='Android')

        # 1) Check DB cache (14 days)
        recent_data = KeywordRelevance.objects.filter(
            keyword=keyword,
            country=country,
            platform=platform,
            last_updated__gte=timezone.now() - timedelta(days=14)
        )

        if recent_data.exists():
            return Response({
                'apps': [
                    {
                        'app_name': entry.app_name,
                        'package_name': entry.package_name,
                        'keywords': entry.keywords,
                    }
                    for entry in recent_data
                ]
            })

        # 2) Fetch fresh data from Google Play
        lib_country = country.lower()

        # Try requested country first, then fall back to US
        try:
            search_results = search(keyword, country=lib_country)
        except Exception:
            # fallback to US if any scraper error
            search_results = search(keyword, country='us')
            lib_country = 'us'

        # If still nothing, just return empty list instead of 500
        if not search_results:
            return Response({'apps': []}, status=200)

        apps_data = []

        for app_data in search_results[:10]:
            pkg = app_data.get('appId')
            if not pkg:
                continue

            # pass the effective lib_country (actual one used)
            desc = fetch_app_description(pkg, country=lib_country)
            if not desc:
                continue

            scored_keywords = extract_keywords_with_scores(desc)
            keyword_list = [
                {'keyword': k, 'score': float(f'{s:.4f}')}
                for k, s in scored_keywords
            ]

            # Save to DB under the ORIGINAL requested country
            KeywordRelevance.objects.update_or_create(
                platform=platform,
                keyword=keyword,
                country=country,
                package_name=pkg,
                defaults={
                    'app_name': app_data.get('title', ''),
                    'keywords': keyword_list,
                    'last_updated': timezone.now(),
                }
            )

            apps_data.append({
                'app_name': app_data.get('title', ''),
                'package_name': pkg,
                'keywords': keyword_list,
            })

        return Response({'apps': apps_data}, status=200)

    except Exception as e:
        # Only truly unexpected errors end up here now
        return Response({'error': str(e)}, status=500)


def trending_keywords_view(request):
    # Get country code from query parameters
    country_code = request.GET.get('country_code', '').lower()
    if not country_code:
        return JsonResponse({"error": "Country code is required as a query parameter, e.g., ?country_code=us"}, status=400)
    
    # Validate and map country code to region
    region = COUNTRY_CODE_TO_REGION.get(country_code)
    if not region:
        return JsonResponse(
            {"error": f"Invalid country code. Supported codes are: {', '.join(COUNTRY_CODE_TO_REGION.keys())}"},
            status=400
        )
    
    # Fetch trending keywords
    keywords = get_trending_keywords(region)
    if not keywords:
        return JsonResponse({"error": "Failed to fetch trending keywords. Try again later."}, status=500)

    # Fetch search volume for each keyword
    keyword_data = []
    for keyword in keywords:
        search_volume = get_keyword_search_volume(keyword)
        keyword_data.append({"keyword": keyword, "search_volume": search_volume})

    return JsonResponse({"country_code": country_code.upper(), "trending_keywords": keyword_data}, safe=False)

def fetch_trends(keywords, geo):
    pytrends = TrendReq(hl='en-US', tz=360, timeout=(10, 30))
    success = False  # Flag to track success
    retries = 5      # Max retries
    trends_data = None

    for attempt in range(retries):
        try:
            # Build payload and fetch data for the specified geo (country code)
            pytrends.build_payload(keywords, cat=0, timeframe='today 12-m', geo=geo, gprop='')
            trends_data = pytrends.interest_over_time()
            success = True
            break  # Exit retry loop on success
        except TooManyRequestsError:
            print(f"Rate limit exceeded for {keywords}. Retrying in 30 seconds...")
            time.sleep(30)  # Wait before retrying
        except ReadTimeout:
            print(f"Read timeout occurred while fetching data for {keywords}. Retrying in 30 seconds...")
            time.sleep(30)  # Wait before retrying

    if not success:
        return None
    return trends_data

@api_view(['GET'])
def get_keyword_trends(request):
    # Extract parameters from the GET request
    country_code = request.GET.get('country_code', '').strip().upper()
    keyword = request.GET.get('keyword', '').strip()

    if not country_code or not keyword:
        return Response({"error": "Country code and keyword are required."}, status=400)

    # List of valid country codes for geo parameter in pytrends
    valid_country_codes = ['US', 'IN', 'GB', 'CA', 'AU', 'BR', 'DE', 'FR']

    # Validate country code
    if country_code not in valid_country_codes:
        return Response({
            "error": f"Invalid country code! Please enter one of the following: {', '.join(valid_country_codes)}"
        }, status=400)

    # Fetch trends for the user-provided keyword in the selected country
    trends_data = fetch_trends([keyword], geo=country_code)

    if trends_data is None or trends_data.empty:
        return Response({"error": "No trend data available for the specified keyword."}, status=404)

    # Convert trends data to a format suitable for the API response
    # Convert the index (timestamps) to a string format and include both date and volume
    trend_data_list = [
        {
            "date": timestamp.strftime('%Y-%m-%d'),  # Format date as YYYY-MM-DD
            "volume": int(value)  # Convert the volume to an integer
        }
        for timestamp, value in trends_data[keyword].to_dict().items()
    ]

    return Response({
        "country_code": country_code,
        "keyword": keyword,
        "trend_data": trend_data_list
    })

@require_GET
def fetch_app_rankings(request):
    """
    GET /api/google-scraper/fetch-rankings/?country=us&category=games&days_ago=0

    - Check DB (fresh within 15 days) for FREE/PAID/GROSSING.
    - If any list missing, fetch via search(), store, then return from DB.
    """
    try:
        country = (request.GET.get('country') or 'us').lower()
        category = (request.GET.get('category') or 'games').lower()
        days_ago = int(request.GET.get('days_ago', 0))  # only used for "date" display
        date_str = (timezone.now() - timedelta(days=days_ago)).date().isoformat()

        platform, _ = Platform.objects.get_or_create(name='Android')
        fresh_cutoff = timezone.now() - timedelta(days=15)

        def have_fresh_rows(rank_type):
            return AppRanking.objects.filter(
                country=country,
                category=category,
                ranking_type=rank_type,
                last_updated__gte=fresh_cutoff
            ).exists()

        free_ok = have_fresh_rows('FREE')
        paid_ok = have_fresh_rows('PAID')
        gross_ok = have_fresh_rows('GROSSING')

        # If any list is missing, (re)fetch just that list and store
        if not (free_ok and paid_ok and gross_ok):
            # Build queries exactly like your working version
            q_free = f"{category} top free"
            q_paid = f"{category} top paid"
            q_gross = f"{category} top grossing"

            # Fetch only the missing ones
            missing = []
            if not free_ok:   missing.append(('FREE', q_free))
            if not paid_ok:   missing.append(('PAID', q_paid))
            if not gross_ok:  missing.append(('GROSSING', q_gross))

            with transaction.atomic():
                for rtype, query in missing:
                    results = search(query, country=country) or []

                    # clear old rows for this type/country/category so we can insert cleanly
                    AppRanking.objects.filter(
                        country=country, category=category, ranking_type=rtype
                    ).delete()

                    rows = []
                    for idx, res in enumerate(results[:100], start=1):
                        app = _get_or_upsert_app(platform, res, category_hint=category, country=country)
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

        # Now read everything back from DB (always DB response)
        free_qs = AppRanking.objects.filter(country=country, category=category, ranking_type='FREE')
        paid_qs = AppRanking.objects.filter(country=country, category=category, ranking_type='PAID')
        gross_qs = AppRanking.objects.filter(country=country, category=category, ranking_type='GROSSING')

        return JsonResponse({
            "date": date_str,
            "country": country.upper(),
            "category": category.title(),
            "top_free_apps": _serialize_rank_rows(free_qs),
            "top_paid_apps": _serialize_rank_rows(paid_qs),
            "top_grossing_apps": _serialize_rank_rows(gross_qs),
        }, safe=False)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

# **********========*********=============*********==============***********============************
# @api_view(['GET'])
# def get_localized_app_data(request):
#     package_name = request.query_params.get('package_name')
#     country = request.query_params.get('country', 'US')  # default to US

#     if not package_name or not country:
#         return Response({'error': 'Package name and country are required.'}, status=status.HTTP_400_BAD_REQUEST)

#     try:
#         platform, _ = Platform.objects.get_or_create(name='Android')

#         # Check if we already have localized data
#         localized = LocalizedAppData.objects.filter(
#             app__package_name=package_name,
#             app__platform=platform,
#             country=country,
#             last_updated__gte=timezone.now() - timedelta(days=14)
#         ).first()

#         if localized:
#             return Response(localized.to_dict(), status=status.HTTP_200_OK)

#         # Fetch from Google Play
#         lang = get_language_by_country(country)
#         scraper = GooglePlayScraper()
#         app_info = scraper.get_app_details(package_name, country=country, language=lang)

#         app, _ = AppData.objects.get_or_create(
#             platform=platform,
#             package_name=package_name,
#             defaults={  # fallback if app didn't exist
#                 'title': app_info.get('title'),
#                 'description': app_info.get('description'),
#                 'developer': app_info.get('developer'),
#                 'developer_id': app_info.get('developer_id'),
#                 'genre': app_info.get('genre'),
#                 'genre_id': app_info.get('genre_id'),
#                 'icon': app_info.get('icon'),
#                 'url': app_info.get('url'),
#                 'content_rating': app_info.get('content_rating'),
#                 'size': app_info.get('size'),
#                 'installs': app_info.get('installs'),
#                 'min_installs': app_info.get('min_installs'),
#                 'max_installs': app_info.get('max_installs'),
#                 'score': app_info.get('score'),
#                 'price': app_info.get('price'),
#                 'free': app_info.get('free'),
#                 'currency': app_info.get('currency'),
#                 'price_text': app_info.get('price_text'),
#                 'offers_in_app_purchases': app_info.get('offers_in_app_purchases'),
#                 'version': app_info.get('version'),
#                 'updated': app_info.get('updated'),
#                 'release_date': app_info.get('release_date'),
#                 'last_updated': timezone.now()
#             }
#         )

#         # ASO Analysis
#         keywords = analyze_keywords(app_info.get("description"))
#         rating_analysis = analyze_ratings(app_info.get("ratings", 0))
#         screenshot_quality = assess_screenshot_quality(app_info.get("screenshots", []))
#         review_sentiment = analyze_reviews_sentiment(app_info.get("score", 0))
#         competitor_analysis = perform_competitor_analysis(package_name, country)

#         localized_data = LocalizedAppData.objects.create(
#             app=app,
#             country=country,
#             language=lang,
#             title=app_info.get('title'),
#             description=app_info.get('description'),
#             summary=app_info.get('summary', ''),
#             rating=app_info.get('score'),
#             installs=app_info.get('installs'),
#             screenshots=app_info.get('screenshots', []),
#             icon_url=app_info.get('icon'),
#             aso_keywords=keywords,
#             rating_analysis=rating_analysis,
#             screenshot_quality=screenshot_quality,
#             review_sentiment=review_sentiment,
#             competitor_analysis=competitor_analysis,
#         )

#         return Response(localized_data.to_dict(), status=status.HTTP_200_OK)

#     except Exception as e:
#         return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

# **********========*********=============*********==============***********============************
@csrf_exempt
def get_localized_app_data(request):
    if request.method == "POST":
        try:
            # Parse JSON payload
            data = json.loads(request.body)

            # Get package_name and country from the request
            package_name = data.get("package_name")
            country = data.get("country")

            # Validate inputs
            if not package_name or not country:
                return JsonResponse({"error": "Package name and country are required."}, status=400)

            # Fetch app details using google-play-scraper
            lang = get_language_by_country(country)
            app_details = app(package_name, lang=lang, country=country)

            # Prepare localized response data
            localized_data = {
                "title": app_details.get("title"),
                "description": app_details.get("description"),
                "summary": app_details.get("summary"),
                "installs": app_details.get("installs"),
                "ratings": app_details.get("ratings"),
                "score": app_details.get("score"),
                "screenshots": app_details.get("screenshots"),
                "icon": app_details.get("icon"),
                "content_rating": app_details.get("contentRating"),
                "updated": app_details.get("updated"),
                "version": app_details.get("version"),
                "size": app_details.get("size"),
                "developer": app_details.get("developer"),
                "currency": app_details.get("currency"),
                "price": app_details.get("price"),
            }

            # ASO audit data
            aso_audit_data = {
                "keywords": analyze_keywords_old(app_details.get("description")),
                "rating_analysis": analyze_ratings_old(app_details.get("ratings")),
                "screenshot_quality": assess_screenshot_quality_old(app_details.get("screenshots")),
                "review_sentiment": analyze_reviews_sentiment_old(app_details.get("score")),
                "competitor_analysis": perform_competitor_analysis_old(package_name, country),
            }

            # Combine localized data and ASO audit data
            response_data = {
                "localized_data": localized_data,
                "aso_audit": aso_audit_data
            }

            return JsonResponse(response_data, status=200)

        except Exception as e:
            return JsonResponse({"error": str(e)}, status=500)

    return JsonResponse({"error": "Invalid request method. Use POST."}, status=400)


@api_view(['GET'])
def google_suggestions_view(request):
    query = request.GET.get('keyword')
    if not query:
        return Response({"error": "Keyword is required"}, status=400)

    # Check DB first
    existing = GoogleSuggestion.objects.filter(
        keyword__iexact=query,
        last_updated__gte=timezone.now() - timedelta(days=14)
    ).first()

    if existing:
        return Response({
            "keyword": existing.keyword,
            "suggestions": existing.suggestions,
            "last_updated": existing.last_updated
        })

    # Else fetch using Selenium
    suggestions = fetch_playstore_suggestions_with_selenium(query)

    record, _ = GoogleSuggestion.objects.update_or_create(
        keyword=query,
        defaults={"suggestions": suggestions, "last_updated": timezone.now()}
    )
    return Response({
        "keyword": record.keyword,
        "suggestions": record.suggestions,
        "last_updated": record.last_updated,
        "note": "Empty means Google didn’t show suggestions right now." if not suggestions else None
    }, status=status.HTTP_200_OK)
