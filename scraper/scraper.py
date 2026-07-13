import requests
from bs4 import BeautifulSoup
import json
from datetime import datetime, timezone
import logging
from google_play_scraper import app, search, reviews, Sort

logger = logging.getLogger(__name__)

class GooglePlayScraper:
    def __init__(self):
        self.base_url = "https://play.google.com/store"
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Cache-Control': 'max-age=0'
        }

    def get_app_details(self, package_name, country='US', language='en'):
        try:
            # Use google-play-scraper package
            result = app(
                package_name,
                lang=language,
                country=country
            )
            
            # Convert price string to decimal
            price_str = str(result.get('price', '0'))
            price = float(price_str.replace('$', '').replace(',', '')) if price_str != 'Free' else 0.0
            
            # Convert installs string to numbers
            installs_str = str(result.get('installs', '0+'))
            installs_str = installs_str.replace('+', '').replace(',', '')
            min_installs = int(installs_str) if installs_str.isdigit() else 0
            max_installs = min_installs * 2 if min_installs > 0 else 0
            
            # Handle updated date
            updated = result.get('updated')
            if isinstance(updated, str):
                updated = datetime.strptime(updated, '%Y-%m-%d')
            elif isinstance(updated, int):
                # If it's a timestamp
                updated = datetime.fromtimestamp(updated)
            else:
                updated = timezone.now()
            
            return {
                'package_name': package_name,
                'title': result.get('title', 'Not found'),
                'description': result.get('description', 'Not found'),
                'developer': result.get('developer', 'Not found'),
                'developer_id': result.get('developerId', 'Not found'),
                'genre': result.get('genre', 'Not found'),
                'genre_id': result.get('genreId', 'Not found'),
                'icon': result.get('icon', ''),
                'url': result.get('url', ''),
                'content_rating': result.get('contentRating', 'Not found'),
                'size': result.get('size', 'Not found'),
                'installs': result.get('installs', 'Not found'),
                'min_installs': min_installs,
                'max_installs': max_installs,
                'score': float(result.get('score', 0.0)),
                'price': price,
                'free': price == 0,
                'currency': 'USD',
                'price_text': str(result.get('price', 'Free')),
                'offers_in_app_purchases': result.get('offersIAP', False),
                'version': result.get('version', 'Not found'),
                'updated': updated,
                'release_date': updated.date(),  # Using updated date as release date since it's not provided
                'platform': 'Android'  # This will be set by the view
            }
        except Exception as e:
            logger.error(f"Error fetching app details: {str(e)}")
            raise Exception(f"Failed to fetch app details: {str(e)}")

    def get_app_reviews(self, package_name, lang='en', country='us'):
        try:
            result, _ = reviews(
                package_name,
                lang=lang,
                country=country,
                sort=Sort.NEWEST,
                count=20  # you can increase this as needed
            )

            formatted_reviews = []
            for r in result:
                formatted_reviews.append({
                    'review_id': r['reviewId'],
                    'user_name': r['userName'],
                    'rating': r['score'],
                    'comment': r['content'],
                    'date': r['at'].strftime('%Y-%m-%d') if r.get('at') else '',
                    'sentiment': 'positive' if r['score'] >= 4 else 'negative' if r['score'] <= 2 else 'neutral'
                })
            return formatted_reviews
        except Exception as e:
            logger.error(f"Error fetching app reviews for {package_name}: {str(e)}")
            return []

    def get_app_permissions(self, package_name):
        try:
            # Try different URL formats
            urls = [
                f"{self.base_url}/apps/details?id={package_name}&hl=en",
                f"{self.base_url}/store/apps/details?id={package_name}&hl=en",
                f"https://play.google.com/store/apps/details?id={package_name}&hl=en"
            ]
            
            response = None
            for url in urls:
                try:
                    response = requests.get(url, headers=self.headers)
                    response.raise_for_status()
                    if response.status_code == 200:
                        break
                except:
                    continue
            
            if not response or response.status_code != 200:
                raise Exception(f"Failed to fetch app data from any URL for {package_name}")
            
            soup = BeautifulSoup(response.text, 'html.parser')
            permissions = []
            
            # Try different selectors for permissions section
            permissions_sections = [
                soup.find('div', {'class': 'W4P4ne'}),
                soup.find('div', {'class': 'hAyfc'}),
                soup.find('div', {'class': 'W4P4ne', 'data-g-id': 'permissions'}),
                soup.find('div', {'class': 'W4P4ne', 'data-g-id': 'permissions-section'})
            ]
            
            for section in permissions_sections:
                if section:
                    # Try different selectors for permission elements
                    permission_elements = section.find_all(['div', 'span'], {'class': ['Ld1pR', 'BgcNfc', 'L2o20d']})
                    
                    for element in permission_elements:
                        # Try to find permission name and description
                        name_element = element.find(['div', 'span'], {'class': ['BgcNfc', 'Ld1pR']})
                        desc_element = element.find(['div', 'span'], {'class': ['L2o20d', 'BgcNfc']})
                        
                        if name_element:
                            permission_name = name_element.text.strip()
                            description = desc_element.text.strip() if desc_element else ''
                            
                            if permission_name and permission_name not in [p['permission'] for p in permissions]:
                                permissions.append({
                                    'permission': permission_name,
                                    'description': description
                                })
            
            # Log the HTML content for debugging
            logger.info(f"HTML content for {package_name}: {soup.prettify()[:1000]}")  # First 1000 chars for brevity
            logger.info(f"Extracted permissions for {package_name}: {permissions}")
            
            return permissions
        except Exception as e:
            logger.error(f"Error fetching app permissions: {str(e)}")
            raise

    def search_keywords(self, keyword):
        try:
            # Use google-play-scraper package's search function
            search_results = search(keyword, lang='en', country='us', n_hits=10)
            
            # Calculate search volume based on number of results
            search_volume = len(search_results)
            
            # Determine competition level based on search volume
            competition = 'high' if search_volume > 100 else 'medium' if search_volume > 50 else 'low'
            
            # Extract suggested keywords from app titles and descriptions
            suggested_keywords = []
            for app in search_results:
                # Add app title as a keyword
                if app.get('title'):
                    suggested_keywords.append(app['title'])
                
                # Add genre as a keyword
                if app.get('genre'):
                    suggested_keywords.append(app['genre'])
                
                # Add developer as a keyword
                if app.get('developer'):
                    suggested_keywords.append(app['developer'])
            
            # Remove duplicates and limit to 5 keywords
            suggested_keywords = list(set(suggested_keywords))[:5]
            
            return {
                'search_volume': search_volume,
                'competition': competition,
                'suggested_keywords': suggested_keywords
            }
        except Exception as e:
            logger.error(f"Error searching keywords: {str(e)}")
            raise

    def get_app_rankings(self, package_name):
        try:
            url = f"{self.base_url}/apps/details?id={package_name}&hl=en"
            response = requests.get(url, headers=self.headers)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            rankings = []
            
            # Extract rankings
            category = soup.find('a', {'itemprop': 'genre'}).text.strip()
            rank_element = soup.find('div', {'class': 'BHMmbe'})
            if rank_element:
                rank = int(rank_element.text.strip().replace(',', ''))
                rankings.append({
                    'category': category,
                    'rank': rank,
                    'country': 'US'  # Default to US for now
                })
            
            return rankings
        except Exception as e:
            logger.error(f"Error fetching app rankings: {str(e)}")
            raise

    def search_apps(self, query):
        try:
            url = f"{self.base_url}/search?q={query}&c=apps"
            response = requests.get(url, headers=self.headers)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            apps = []
            
            # Extract app data from search results
            app_elements = soup.find_all('div', {'class': 'Vpfmgd'})
            for element in app_elements[:20]:  # Limit to first 20 results
                try:
                    package_name = element.find('a', {'class': 'poRVub'})['href'].split('=')[-1]
                    title = element.find('div', {'class': 'WsMG1c'}).text.strip()
                    developer = element.find('div', {'class': 'Ktdaqe'}).text.strip()
                    rating = float(element.find('div', {'class': 'pf5lIe'}).find('div')['aria-label'].split()[0])
                    reviews_count = int(element.find('span', {'class': 'EymY4b'}).text.strip().replace(',', ''))
                    price = element.find('span', {'class': 'VfPpfd'}).text.strip()
                    
                    # Get more details for each app
                    app_details = self.get_app_details(package_name)
                    
                    apps.append({
                        'package_name': package_name,
                        'title': title,
                        'description': app_details.get('description', ''),
                        'developer': developer,
                        'developer_id': app_details.get('developer_id', ''),
                        'category': app_details.get('genre', ''),
                        'rating': rating,
                        'reviews_count': reviews_count,
                        'installs': app_details.get('installs', ''),
                        'price': price,
                        'size': app_details.get('size', ''),
                        'updated': app_details.get('updated', ''),
                        'content_rating': app_details.get('content_rating', '')
                    })
                except Exception as e:
                    logger.error(f"Error processing app in search results: {str(e)}")
                    continue
            
            return apps
        except Exception as e:
            logger.error(f"Error searching apps: {str(e)}")
            raise

class AppStoreScraper:
    def __init__(self):
        self.base_url = "https://itunes.apple.com"
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }

    def get_app_details(self, app_id):
        try:
            url = f"{self.base_url}/lookup?id={app_id}"
            response = requests.get(url, headers=self.headers)
            response.raise_for_status()
            
            data = response.json()
            if not data.get('results'):
                raise Exception("App not found")
            
            app_data = data['results'][0]
            
            return {
                'bundle_id': app_data.get('bundleId'),
                'title': app_data.get('trackName'),
                'description': app_data.get('description'),
                'developer': app_data.get('artistName'),
                'developer_id': app_data.get('artistId'),
                'category': app_data.get('primaryGenreName'),
                'rating': app_data.get('averageUserRating'),
                'reviews_count': app_data.get('userRatingCount'),
                'price': app_data.get('formattedPrice'),
                'size': f"{app_data.get('fileSizeBytes', 0) / (1024*1024):.2f} MB",
                'updated': app_data.get('currentVersionReleaseDate'),
                'content_rating': app_data.get('contentAdvisoryRating')
            }
        except Exception as e:
            logger.error(f"Error fetching app details: {str(e)}")
            raise 