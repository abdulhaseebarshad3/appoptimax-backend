import requests
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service
from google_play_scraper import app, search
from google_play_scraper import app as gp_app
from pytrends.request import TrendReq
from pytrends.exceptions import TooManyRequestsError, ResponseError
from functools import lru_cache
from pytrends.exceptions import ResponseError as PytrendsResponseError, TooManyRequestsError
from xml.etree import ElementTree
from datetime import timedelta
import time
import re
import os
import math
from django.utils import timezone
from .models import AppData, AppRanking, Platform, TrendingKeyword
from sklearn.feature_extraction.text import TfidfVectorizer
from decimal import Decimal, InvalidOperation
from django.db import transaction
from typing import List
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from django.conf import settings


# scraper/utils.py
import logging
from io import BytesIO
from datetime import datetime
from PIL import Image

logger = logging.getLogger(__name__)


def safe_avg(values):
    values = [v for v in values if isinstance(v, (int, float))]
    if not values:
        return 0.0
    return sum(values) / len(values)

# ------------------------------
# GOOGLE TRENDS
# ------------------------------
# _pytrend = TrendReq(
#     hl="en-US",
#     tz=0,
#     retries=2,
#     backoff_factor=0.3,
#     timeout=(3, 10),
# )

_pytrend = TrendReq(
    hl="en-US",
    tz=0,
    retries=5,
    backoff_factor=0.5,
    timeout=(10, 25),
)

@lru_cache(maxsize=256)
def _fetch_trend_avg(keyword: str, country: str) -> int:
    """
    Internal helper with caching. Returns 0–100 interest index.
    Raises TooManyRequestsError or other exceptions on failure.
    """
    kw = keyword.strip()
    if not kw:
        return 0

    geo = (country or "US").upper()
    _pytrend.build_payload([kw], timeframe="today 3-m", geo=geo)
    df = _pytrend.interest_over_time()

    if df is None or df.empty:
        return 0

    return int(df[kw].mean())

def get_search_volume(keyword: str, country: str = "US") -> int | None:
    """
    Returns a 0–100 index from Google Trends.
    - int 0–100: real interest
    - None: could not fetch (429, network error, etc.)
    """
    try:
        return _fetch_trend_avg(keyword.lower(), country.upper())
    except TooManyRequestsError:
        logger.warning(
            "Google Trends 429 (rate limit) for keyword=%s, country=%s",
            keyword, country,
        )
        return None
    except Exception as e:
        logger.warning(
            "Google Trends error for keyword=%s, country=%s: %s",
            keyword, country, e,
        )
        return None


# ------------------------------
# SAFE AVE
# ------------------------------
# def safe_avg(values, default=0.5):
#     v = [i for i in values if i is not None]
#     return sum(v) / len(v) if v else default


# ------------------------------
# KEYWORD OPTIMIZATION SCORE
# ------------------------------
def keyword_optimization_score(title, summary, description):
    text = " ".join([
        title or "",
        summary or "",
        description or "",
    ]).lower()

    # take first 5 meaningful words from title as “core keywords”
    title_words = [w for w in (title or "").split() if len(w) > 2]
    target_keywords = title_words[:5]

    if not text.strip() or not target_keywords:
        return 0.3  # we know almost nothing

    hits = sum(1 for k in target_keywords if k.lower() in text)
    coverage = hits / len(target_keywords)  # 0–1

    # Title length factor – 22–35 chars is “nice”
    t_len = len(title or "")
    if t_len == 0:
        length_factor = 0.6
    elif 22 <= t_len <= 35:
        length_factor = 1.0
    elif t_len < 18 or t_len > 45:
        length_factor = 0.8
    else:
        length_factor = 0.9

    base = 0.4 + 0.6 * coverage
    score = base * length_factor
    return round(max(0.0, min(1.0, score)), 3)


# ------------------------------
# RATINGS + REVIEWS SENTIMENT (SIMPLE)
# ------------------------------
def ratings_reviews_score(rating: float, ratings_count: int):
    if not rating:
        return 0.5

    # normalised rating (0–1)
    base = rating / 5.0

    # trust factor based on volume (log scale; 10^6 ratings ~ 1.0)
    ratings_count = max(ratings_count or 0, 1)
    trust = 0.2 + 0.8 * min(1.0, math.log10(ratings_count) / 6.0)

    score = base * trust
    return round(min(1.0, score), 3)


# ------------------------------
# CREATIVES / SCREENSHOTS SCORE
# ------------------------------
def creatives_quality_score(screenshot_urls):
    if not screenshot_urls:
        return 0.3

    per_shot_scores = []

    for url in screenshot_urls[:8]:
        try:
            r = requests.get(url, timeout=6)
            r.raise_for_status()

            img = Image.open(BytesIO(r.content)).convert("RGB")
            w, h = img.size

            # resolution factor vs ~1080x1920
            res_factor = min(1.0, (w * h) / (1080 * 1920))

            per_shot_scores.append(res_factor)
        except Exception:
            per_shot_scores.append(0.5)  # neutral on failure

    avg_res = safe_avg(per_shot_scores)

    # more screenshots up to 8 is good
    count_factor = min(1.0, len(screenshot_urls) / 8.0)

    score = 0.3 + 0.7 * avg_res * count_factor
    return round(min(1.0, score), 3)


# ------------------------------
# LOCALIZATION SCORE
# ------------------------------
def localization_score(locale_count):
    if not locale_count or locale_count <= 1:
        return 0.3
    if locale_count < 5:
        return 0.6
    if locale_count < 15:
        return 0.8
    return 1.0


# ------------------------------
# UPDATE FREQUENCY SCORE
# ------------------------------
def update_frequency_score(updated_value):
    try:
        if isinstance(updated_value, (int, float)):
            dt = datetime.fromtimestamp(updated_value, tz=timezone.utc)
        elif isinstance(updated_value, str):
            # some versions return ISO string
            dt = datetime.fromisoformat(updated_value)
        else:
            return 0.5

        days = (datetime.now(timezone.utc) - dt).days
    except Exception:
        return 0.5

    if days <= 30:
        return 1.0
    elif days <= 90:
        return 0.8
    elif days <= 180:
        return 0.6
    elif days <= 365:
        return 0.5
    else:
        return 0.3


# ------------------------------
# COMPETITOR GAP SCORE
# ------------------------------
def competitor_gap_score(own_score, competitor_scores):
    if not isinstance(own_score, (int, float)):
        return 0.6

    competitor_scores = [
        s for s in (competitor_scores or [])
        if isinstance(s, (int, float))
    ]
    if not competitor_scores:
        return 0.6

    avg_comp = safe_avg(competitor_scores)
    diff = own_score - avg_comp  # positive means you’re better

    if diff >= 0.3:
        score = 1.0
    elif diff >= 0.1:
        score = 0.85
    elif diff >= -0.1:
        score = 0.7
    elif diff >= -0.3:
        score = 0.5
    else:
        score = 0.35

    return round(score, 3)


# ------------------------------
# FINAL OVERALL SCORE
# ------------------------------
def calculate_overall_score(parts):
    weights = {
        "keyword_optimization": 0.30,
        "ratings_reviews": 0.20,
        "creatives_quality": 0.20,
        "localization": 0.10,
        "update_frequency": 0.10,
        "competitor_gap": 0.10,
    }
    total = sum(parts[k] * weights[k] for k in weights)
    return round(total, 3)


# logger = logging.getLogger(__name__)
STOP_WORDS = {"the", "is", "and", "to", "a", "of", "in", "it", "for", "this", "on", "that", "with", "as", "are"}

def star_to_sentiment(score):
    if score >= 4:
        return "positive"
    elif score <= 2:
        return "negative"
    return "neutral"

def analyze_keywords(description):
    # Real-time keyword extraction logic can be implemented here
    keywords = description.split()  # For simplicity, split description into words
    return {
        "keywords_found": keywords,
        "keyword_count": len(keywords)
    }

def analyze_ratings(ratings):
    # Analyze the ratings and return relevant data
    if ratings:
        return {
            "average_rating": ratings / 1000000,  # Convert to 1-5 scale (simplified)
            "rating_count": ratings
        }
    return {"average_rating": 0, "rating_count": 0}

def assess_screenshot_quality(screenshots):
    # Assess screenshot quality (using actual data)
    return {
        "total_screenshots": len(screenshots),
        "high_quality": len(screenshots) >= 3  # Example criterion
    }

def analyze_reviews_sentiment(score):
    # Analyze sentiment based on score
    if score >= 4:
        sentiment = "positive"
    elif score == 3:
        sentiment = "neutral"
    else:
        sentiment = "negative"
    
    return {
        "sentiment": sentiment,
        "score": score
    }

def perform_competitor_analysis(package_name, country):
    # Perform actual competitor analysis by fetching competitor apps
    competitors = []  # Placeholder for actual competitor URLs
    # Example logic: fetch competitors based on category or similar apps
    return {
        "top_competitors": competitors,
        "market_position": "Top 10 in category"  # This can be determined based on actual data
    }

def get_language_by_country(country):
    language_map = {
        "AF": "ps",  # Afghanistan
        "AL": "sq",  # Albania
        "DZ": "ar",  # Algeria
        "AD": "ca",  # Andorra
        "AO": "pt",  # Angola
        "AG": "en",  # Antigua and Barbuda
        "AR": "es",  # Argentina
        "AM": "hy",  # Armenia
        "AU": "en",  # Australia
        "AT": "de",  # Austria
        "AZ": "az",  # Azerbaijan
        "BS": "en",  # Bahamas
        "BH": "ar",  # Bahrain
        "BD": "bn",  # Bangladesh
        "BB": "en",  # Barbados
        "BY": "be",  # Belarus
        "BE": "nl",  # Belgium
        "BZ": "en",  # Belize
        "BJ": "fr",  # Benin
        "BT": "dz",  # Bhutan
        "BO": "es",  # Bolivia
        "BA": "bs",  # Bosnia and Herzegovina
        "BW": "en",  # Botswana
        "BR": "pt",  # Brazil
        "BN": "ms",  # Brunei
        "BG": "bg",  # Bulgaria
        "BF": "fr",  # Burkina Faso
        "BI": "fr",  # Burundi
        "CV": "pt",  # Cabo Verde
        "KH": "km",  # Cambodia
        "CM": "fr",  # Cameroon
        "CA": "en",  # Canada
        "CL": "es",  # Chile
        "CN": "zh",  # China
        "CO": "es",  # Colombia
        "KM": "ar",  # Comoros
        "CD": "fr",  # Congo, Democratic Republic of the
        "CG": "fr",  # Congo, Republic of the
        "CR": "es",  # Costa Rica
        "HR": "hr",  # Croatia
        "CU": "es",  # Cuba
        "CY": "el",  # Cyprus
        "CZ": "cs",  # Czech Republic
        "DK": "da",  # Denmark
        "DJ": "fr",  # Djibouti
        "DM": "en",  # Dominica
        "DO": "es",  # Dominican Republic
        "EC": "es",  # Ecuador
        "EG": "ar",  # Egypt
        "SV": "es",  # El Salvador
        "GQ": "es",  # Equatorial Guinea
        "ER": "ti",  # Eritrea
        "EE": "et",  # Estonia
        "SZ": "en",  # Eswatini
        "ET": "am",  # Ethiopia
        "FJ": "en",  # Fiji
        "FI": "fi",  # Finland
        "FR": "fr",  # France
        "GA": "fr",  # Gabon
        "GM": "en",  # Gambia
        "GE": "ka",  # Georgia
        "DE": "de",  # Germany
        "GH": "en",  # Ghana
        "GR": "el",  # Greece
        "GT": "es",  # Guatemala
        "GN": "fr",  # Guinea
        "GW": "pt",  # Guinea-Bissau
        "GY": "en",  # Guyana
        "HT": "ht",  # Haiti
        "HN": "es",  # Honduras
        "HU": "hu",  # Hungary
        "IS": "is",  # Iceland
        "IN": "hi",  # India
        "ID": "id",  # Indonesia
        "IR": "fa",  # Iran
        "IQ": "ar",  # Iraq
        "IE": "en",  # Ireland
        "IL": "he",  # Israel
        "IT": "it",  # Italy
        "JM": "en",  # Jamaica
        "JP": "ja",  # Japan
        "JE": "en",  # Jersey
        "JO": "ar",  # Jordan
        "KZ": "kk",  # Kazakhstan
        "KE": "sw",  # Kenya
        "KI": "en",  # Kiribati
        "KR": "ko",  # South Korea
        "KW": "ar",  # Kuwait
        "KG": "ky",  # Kyrgyzstan
        "LA": "lo",  # Laos
        "LV": "lv",  # Latvia
        "LB": "ar",  # Lebanon
        "LS": "en",  # Lesotho
        "LR": "en",  # Liberia
        "LY": "ar",  # Libya
        "LI": "de",  # Liechtenstein
        "LT": "lt",  # Lithuania
        "LU": "lb",  # Luxembourg
        "MG": "mg",  # Madagascar
        "MW": "en",  # Malawi
        "MY": "ms",  # Malaysia
        "MV": "dv",  # Maldives
        "ML": "fr",  # Mali
        "MT": "mt",  # Malta
        "MH": "en",  # Marshall Islands
        "MR": "ar",  # Mauritania
        "MU": "en",  # Mauritius
        "MX": "es",  # Mexico
        "FM": "en",  # Micronesia
        "MD": "ro",  # Moldova
        "MC": "fr",  # Monaco
        "MN": "mn",  # Mongolia
        "ME": "sr",  # Montenegro
        "MA": "ar",  # Morocco
        "MZ": "pt",  # Mozambique
        "MM": "my",  # Myanmar
        "NA": "en",  # Namibia
        "NR": "na",  # Nauru
        "NP": "ne",  # Nepal
        "NL": "nl",  # Netherlands
        "NZ": "en",  # New Zealand
        "NI": "es",  # Nicaragua
        "NE": "fr",  # Niger
        "NG": "en",  # Nigeria
        "NO": "no",  # Norway
        "OM": "ar",  # Oman
        "PK": "ur",  # Pakistan
        "PW": "en",  # Palau
        "PA": "es",  # Panama
        "PG": "en",  # Papua New Guinea
        "PY": "es",  # Paraguay
        "PE": "es",  # Peru
        "PH": "en",  # Philippines
        "PL": "pl",  # Poland
        "PT": "pt",  # Portugal
        "QA": "ar",  # Qatar
        "RE": "fr",  # Réunion
        "RO": "ro",  # Romania
        "RU": "ru",  # Russia
        "RW": "rw",  # Rwanda
        "KN": "en",  # Saint Kitts and Nevis
        "LC": "en",  # Saint Lucia
        "VC": "en",  # Saint Vincent and the Grenadines
        "WS": "sm",  # Samoa
        "SM": "it",  # San Marino
        "ST": "pt",  # São Tomé and Príncipe
        "SA": "ar",  # Saudi Arabia
        "SN": "fr",  # Senegal
        "RS": "sr",  # Serbia
        "SC": "en",  # Seychelles
        "SL": "en",  # Sierra Leone
        "SG": "en",  # Singapore
        "SK": "sk",  # Slovakia
        "SI": "sl",  # Slovenia
        "SB": "en",  # Solomon Islands
        "SO": "so",  # Somalia
        "ZA": "en",  # South Africa
        "ES": "es",  # Spain
        "LK": "si",  # Sri Lanka
        "SD": "ar",  # Sudan
        "SR": "nl",  # Suriname
        "SZ": "en",  # Swaziland
        "SE": "sv",  # Sweden
        "CH": "de",  # Switzerland
        "SY": "ar",  # Syria
        "TW": "zh",  # Taiwan
        "TJ": "tg",  # Tajikistan
        "TZ": "sw",  # Tanzania
        "TH": "th",  # Thailand
        "TG": "fr",  # Togo
        "TO": "en",  # Tonga
        "TT": "en",  # Trinidad and Tobago
        "TN": "ar",  # Tunisia
        "TR": "tr",  # Turkey
        "TM": "tk",  # Turkmenistan
        "TV": "en",  # Tuvalu
        "UG": "en",  # Uganda
        "UA": "uk",  # Ukraine
        "AE": "ar",  # United Arab Emirates
        "GB": "en",  # United Kingdom
        "US": "en",  # United States
        "UY": "es",  # Uruguay
        "UZ": "uz",  # Uzbekistan
        "VU": "bi",  # Vanuatu
        "VA": "it",  # Vatican City
        "VE": "es",  # Venezuela
        "VN": "vi",  # Vietnam
        "WF": "fr",  # Wallis and Futuna
        "EH": "ar",  # Western Sahara
        "YE": "ar",  # Yemen
        "ZM": "en",  # Zambia
        "ZW": "en",  # Zimbabwe
    }
    return language_map.get(country, "Unknown")


def get_category_keywords(category_name):
    default_keywords = {
    "social": ["chat", "messaging", "social network", "video call", "live streaming", "dating", "friends", "group chat", "video sharing", "photo sharing", "social app", "community app"],
    "games": ["multiplayer", "puzzle", "action", "adventure", "strategy", "role-playing", "arcade", "battle royale", "racing games", "shooter games", "casual games", "simulation", "brain games"],
    "entertainment": ["movies", "TV shows", "streaming", "media player", "video player", "music player", "podcasts", "live TV", "comedy", "cinema", "entertainment app"],
    "productivity": ["to-do list", "notes", "task manager", "reminder", "calendar", "planner", "office suite", "document editor", "pdf reader", "file manager", "project management", "time management"],
    "health & Fitness": ["workout", "fitness tracker", "weight loss", "diet", "nutrition", "exercise", "yoga", "meditation", "running", "step counter", "fitness app", "calorie tracker", "health tips"],
    "education": ["learning", "courses", "online classes", "tutoring", "study", "exam preparation", "language learning", "educational games", "coding", "math", "science", "education app"],
    "finance": ["banking", "payment", "wallet", "savings", "investing", "cryptocurrency", "personal finance", "loans", "money transfer", "expense tracker", "credit score", "budgeting"],
    "music & audio": ["music player", "audio", "streaming", "radio", "podcasts", "playlist", "music download", "MP3", "sound", "lyrics", "audio books", "equalizer", "audio recorder"],
    "lifestyle": ["fashion", "shopping", "fitness", "travel", "food", "health", "dating", "hobbies", "beauty", "relaxation", "spiritual", "DIY", "lifestyle apps"],
    "photography": ["photo editor", "camera", "collage maker", "filters", "selfie", "photography app", "photo effects", "video editing", "DSLR", "image retouching", "photo filters"],
    "news & magazines": ["news", "headlines", "live updates", "magazines", "news app", "global news", "politics", "technology news", "sports news", "breaking news", "daily news"],
    "travel & local": ["hotel booking", "flight booking", "maps", "travel planner", "local guide", "GPS", "city guide", "trip planner", "food delivery", "taxi booking", "travel deals"],
    "shopping": ["online shopping", "deals", "discounts", "e-commerce", "product search", "price comparison", "coupons", "fashion", "clothes", "electronics", "shopping app"],
    "food & drink": ["food delivery", "recipes", "cooking", "restaurants", "grocery delivery", "meal planner", "drink recipes", "food reviews", "takeaway", "healthy eating"],
    "sports": ["live scores", "sports news", "fantasy sports", "football", "basketball", "cricket", "tennis", "match schedule", "fitness tracker", "sports streaming", "betting", "sports app"],
    "tools": ["file manager", "cleaner", "booster", "antivirus", "backup", "screen recorder", "flashlight", "calculator", "VPN", "battery saver", "QR code scanner", "system optimizer"],
    "communication": ["messaging", "email", "video call", "voice call", "chat", "SMS", "VOIP", "phone app", "communication tool", "instant messaging", "secure messaging", "free call app"],
    "books & reference": ["eBook", "PDF reader", "dictionary", "book summary", "audiobook", "literature", "library", "encyclopedia", "reference", "educational books", "text-to-speech", "Bible"],
    "business": ["CRM", "project management", "collaboration", "remote work", "productivity", "accounting", "invoicing", "business app", "task management", "communication tools", "job search"],
    "maps & navigation": ["GPS", "maps", "navigation", "route planner", "traffic", "public transport", "travel guide", "offline maps", "directions", "nearby places", "speed camera"],
    "weather": ["weather forecast", "temperature", "climate", "radar", "storm tracker", "real-time weather", "weather app", "weather alerts", "local weather", "rain prediction"],
    "medical": ["telemedicine", "doctor appointment", "symptom checker", "health tracking", "medical dictionary", "health records", "hospital app", "medicine delivery", "medical reference"],
    "dating": ["meet new people", "match", "dating app", "single", "relationship", "online dating", "chat", "hookup", "find a date", "love", "flirt", "romance"],
    "personalization": ["wallpaper", "themes", "ringtones", "lock screen", "launcher", "icon pack", "widgets", "fonts", "customization", "home screen", "live wallpaper", "aesthetics"],
    "parenting": ["baby tracker", "pregnancy tracker", "parenting tips", "child development", "baby names", "educational games", "child safety", "parental control", "parenting app"],
    "house & home": ["home automation", "smart home", "home security", "real estate", "property listings", "rent", "house buying", "interior design", "home improvement", "DIY", "home services"],
    "art & design": ["drawing", "painting", "graphic design", "digital art", "logo maker", "sketching", "3D design", "photo editing", "animation", "creativity", "design app"],
    "auto & vehicles": ["car maintenance", "vehicle tracking", "driving", "car repair", "car rental", "car services", "automotive", "car sales", "driving assistant", "parking", "fuel", "vehicle tracking"],
    "beauty": ["makeup", "beauty tips", "skincare", "salon booking", "hairstyle", "beauty app", "cosmetic", "fashion", "nail art", "personal care", "wellness"],
    "events": ["event planning", "ticket booking", "party", "concerts", "conference", "festival", "event management", "reminder", "local events", "RSVP", "invites"],
    "libraries & Demo": ["app demo", "app showcase", "preview", "tutorial", "library app", "developer tools", "example projects", "code libraries", "APIs"],
    "comics": ["manga", "comics reader", "anime", "superhero", "webtoon", "graphic novels", "comic strips", "digital comics", "illustration"],
    }
    return default_keywords.get(category_name.lower(), [f"{category_name.lower()} app", f"best {category_name.lower()} tool"])

def fetch_google_suggestions(query):
    url = "http://suggestqueries.google.com/complete/search"
    params = {
        "client": "firefox",
        "q": query
    }
    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        suggestions = response.json()[1]
        return suggestions
    except Exception as e:
        from django.utils.log import logger
        logger.error(f"Error fetching suggestions for '{query}': {str(e)}")
        return []


# def fetch_playstore_suggestions_with_selenium(query):
#     options = Options()
#     options.add_argument('--headless')
#     options.add_argument('--no-sandbox')
#     options.add_argument('--disable-dev-shm-usage')

#     service = Service(ChromeDriverManager().install())
#     driver = webdriver.Chrome(service=service, options=options)

#     try:
#         driver.get("https://play.google.com/store/apps?hl=en")
#         time.sleep(2)

#         search_button = driver.find_element(By.XPATH, '//*[@aria-label="Search"]')
#         search_button.click()
#         # time.sleep(1)

#         search_input = driver.find_element(By.XPATH, '//*[@aria-label="Search Google Play"]')
#         search_input.send_keys(query)
#         time.sleep(2)

#         suggestions_elements = driver.find_elements(By.XPATH, '//ul[@role="listbox"]//li')
#         suggestions = [elem.get_attribute("data-display-text") for elem in suggestions_elements if elem.get_attribute("data-display-text")]

#         return suggestions
#     except Exception as e:
#         print(f"Selenium error: {str(e)}")
#         return []
#     finally:
#         driver.quit()
def _build_driver() -> webdriver.Chrome:
    opts = webdriver.ChromeOptions()
    opts.add_argument("--no-sandbox")
    opts.add_argument("--headless")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--window-size=1280,1024")
    opts.add_argument("--user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36")

    # USE_WDM=1 locally, USE_WDM=0 on PythonAnywhere
    use_wdm = os.getenv("USE_WDM", "0") == "1"
    if use_wdm:
        from selenium.webdriver.chrome.service import Service
        from webdriver_manager.chrome import ChromeDriverManager
        service = Service(ChromeDriverManager().install())
        return webdriver.Chrome(service=service, options=opts)
    else:
        return webdriver.Chrome(options=opts)

def fetch_playstore_suggestions_with_selenium(query: str) -> List[str]:
    driver = _build_driver()
    try:
        # Force English + a stable geo (adjust if you want)
        driver.get("https://play.google.com/store/apps?hl=en&gl=US")

        wait = WebDriverWait(driver, 12)
        search_btn = wait.until(EC.element_to_be_clickable((By.XPATH, '//*[@aria-label="Search"]')))
        search_btn.click()

        search_input = wait.until(EC.presence_of_element_located((By.XPATH, '//*[@aria-label="Search Google Play"]')))
        search_input.clear()
        search_input.send_keys(query)

        # Wait for the listbox to appear and have at least one item
        wait.until(EC.presence_of_element_located((By.XPATH, '//ul[@role="listbox"]')))
        # Give it a moment to populate; Play often renders items async
        wait.until(lambda d: len(d.find_elements(By.XPATH, '//ul[@role="listbox"]//li')) > 0)

        items = driver.find_elements(By.XPATH, '//ul[@role="listbox"]//li')
        suggestions = []
        for li in items:
            txt = li.get_attribute("data-display-text")
            if not txt:
                txt = li.text.strip()
            if txt:
                suggestions.append(txt)

        # Dedupe while preserving order
        seen = set()
        result = [s for s in suggestions if not (s in seen or seen.add(s))]

        # Debug aid: if empty, dump a screenshot & HTML once
        if not result and os.getenv("DEBUG_SCRAPER", "0") == "1":
            driver.save_screenshot("suggest_debug.png")
            with open("suggest_debug.html", "w", encoding="utf-8") as f:
                f.write(driver.page_source)

        return result
    except Exception as e:
        # Optional: log the error in your logger
        print(f"Selenium error: {e}")
        if os.getenv("DEBUG_SCRAPER", "0") == "1":
            driver.save_screenshot("suggest_error.png")
            with open("suggest_error.html", "w", encoding="utf-8") as f:
                f.write(driver.page_source)
        return []
    finally:
        driver.quit()


def clean_text(text):
    return re.sub(r'[^a-zA-Z\s]', '', text.lower())

def extract_keywords_with_scores(text, top_n=10):
    cleaned = clean_text(text)
    vectorizer = TfidfVectorizer(stop_words='english')
    tfidf_matrix = vectorizer.fit_transform([cleaned])
    scores = zip(vectorizer.get_feature_names_out(), tfidf_matrix.toarray()[0])
    sorted_scores = sorted(scores, key=lambda x: x[1], reverse=True)
    return sorted_scores[:top_n]

def fetch_app_description(package_name: str, country: str = "us") -> str:
    """
    Fetch app description for the given package.
    - First try the requested country.
    - If it fails (GDPR / layout / whatever), fall back to US.
    """
    lib_country = (country or "us").lower()

    # First attempt – requested country
    try:
        result = gp_app(package_name, lang='en', country=lib_country)
        return result.get('description', '')
    except Exception:
        # Fallback to US if not already
        if lib_country != 'us':
            try:
                result = gp_app(package_name, lang='en', country='us')
                return result.get('description', '')
            except Exception:
                return ''
        return ''


COUNTRY_CODE_TO_REGION = {
    'us': 'united_states',
    'in': 'india',
    'uk': 'united_kingdom',
    'ca': 'canada',
    'au': 'australia',
    'br': 'brazil',
    'de': 'germany',
    'fr': 'france',
}
pytrends = TrendReq(hl='en-US', tz=360)
def get_trending_keywords(region):
    try:
        trending_searches = pytrends.trending_searches(pn=region)
        return trending_searches.head(20)[0].tolist()  # Return top 20 keywords as a list
    except TooManyRequestsError:
        time.sleep(30)  # Handle rate limits
        return get_trending_keywords(region)

# # Function to fetch search volume for each keyword
def get_keyword_search_volume(keyword):
    try:
        pytrends.build_payload([keyword], cat=0, timeframe='now 7-d', geo='', gprop='')
        interest_over_time = pytrends.interest_over_time()
        if keyword in interest_over_time.columns:  # Check if the keyword is in the dataframe columns
            search_volume = interest_over_time[keyword].sum()  # Total search volume over the time period
            return int(search_volume)  # Convert int64 to int for JSON serializability
        else:
            return 0  # If the keyword is not found, return 0
    except ResponseError:
        return 0  # If there's an error in fetching data, return 0



def _d(val, default=Decimal("0")):
    try:
        return Decimal(str(val)) if val is not None else default
    except (InvalidOperation, ValueError):
        return default
    
# def _get_or_upsert_app(platform, s, category_hint):
#     """
#     Create/Update a minimal AppData row from a search() result.
#     """
#     package = s.get('appId') or s.get('app_id') or s.get('id')
#     if not package:
#         return None

#     defaults = {
#         'title': s.get('title', ''),
#         'description': s.get('description', '') or '',
#         'developer': s.get('developer', '') or '',
#         'developer_id': s.get('developer_id', '') or '',
#         'genre': s.get('genre') or s.get('category') or category_hint or '',
#         'genre_id': (category_hint or '').upper(),
#         'icon': s.get('icon', '') or '',
#         'url': s.get('url', '') or '',
#         'content_rating': s.get('content_rating', '') or '',
#         'size': s.get('size', '') or '',
#         'installs': s.get('installs', '') or '',
#         'min_installs': int(s.get('min_installs') or 0),
#         'max_installs': int(s.get('max_installs') or 0),
#         'score': float(s.get('score') or s.get('rating') or 0.0),
#         'price': _d(s.get('price'), Decimal("0")),
#         'free': bool(s.get('free')) if s.get('free') is not None else True,
#         'currency': s.get('currency') or 'USD',
#         'price_text': s.get('priceText') or s.get('price_text') or ('0' if s.get('free', True) else str(s.get('price') or '')),
#         'offers_in_app_purchases': bool(s.get('offers_in_app_purchases')) if s.get('offers_in_app_purchases') is not None else False,
#         'version': s.get('version', '') or '',
#         'updated': timezone.now(),
#         'release_date': timezone.now().date(),
#         'last_updated': timezone.now(),
#     }

#     app, _ = AppData.objects.update_or_create(
#         platform=platform,
#         package_name=package,
#         defaults=defaults
#     )
#     return app
# ====================================****=====================================
def _get_or_upsert_app(platform, s, category_hint, country="us"):
    """
    Create/Update a minimal AppData row from a search() result.
    """
    package = s.get('appId') or s.get('app_id') or s.get('id')
    if not package:
        return None

    country = (country or "us").lower()
    raw_url = s.get('url') or ''
    if not raw_url and package:
        raw_url = (
            f"https://play.google.com/store/apps/details"
            f"?id={package}&hl=en&gl={country.upper()}"
        )

    defaults = {
        'title': s.get('title', ''),
        'description': s.get('description', '') or '',
        'developer': s.get('developer', '') or '',
        'developer_id': s.get('developer_id', '') or '',
        'genre': s.get('genre') or s.get('category') or category_hint or '',
        'genre_id': (category_hint or '').upper(),
        'icon': s.get('icon', '') or '',
        'url': raw_url,
        'content_rating': s.get('content_rating', '') or '',
        'size': s.get('size', '') or '',
        'installs': s.get('installs', '') or '',
        'min_installs': int(s.get('min_installs') or 0),
        'max_installs': int(s.get('max_installs') or 0),
        'score': float(s.get('score') or s.get('rating') or 0.0),
        'price': _d(s.get('price'), Decimal("0")),
        'free': bool(s.get('free')) if s.get('free') is not None else True,
        'currency': s.get('currency') or 'USD',
        'price_text': (
            s.get('priceText')
            or s.get('price_text')
            or ('0' if s.get('free', True) else str(s.get('price') or ''))
        ),
        'offers_in_app_purchases': (
            bool(s.get('offers_in_app_purchases'))
            if s.get('offers_in_app_purchases') is not None
            else False
        ),
        'version': s.get('version', '') or '',
        'updated': timezone.now(),
        'release_date': timezone.now().date(),
        'last_updated': timezone.now(),
    }

    app, _ = AppData.objects.update_or_create(
        platform=platform,
        package_name=package,
        defaults=defaults
    )
    return app

def _serialize_rank_rows(qs):
    out = []
    for r in qs.select_related('app').order_by('rank'):
        app = r.app
        out.append({
            "rank": r.rank,
            "name": app.title,
            "developer": app.developer,
            "rating": app.score,
            "url": app.url or "",
            "icon": app.icon,
            "price": "Free" if app.free else "Paid",
            "rank_change": "+0",
        })
    return out


def analyze_keywords_old(description):
    # Real-time keyword extraction logic can be implemented here
    keywords = description.split()  # For simplicity, split description into words
    return {
        "keywords_found": keywords,
        "keyword_count": len(keywords)
    }

def analyze_ratings_old(ratings):
    # Analyze the ratings and return relevant data
    if ratings:
        return {
            "average_rating": ratings / 1000000,  # Convert to 1-5 scale (simplified)
            "rating_count": ratings
        }
    return {"average_rating": 0, "rating_count": 0}

def assess_screenshot_quality_old(screenshots):
    # Assess screenshot quality (using actual data)
    return {
        "total_screenshots": len(screenshots),
        "high_quality": len(screenshots) >= 3  # Example criterion
    }

def analyze_reviews_sentiment_old(score):
    # Analyze sentiment based on score
    if score >= 4:
        sentiment = "positive"
    elif score == 3:
        sentiment = "neutral"
    else:
        sentiment = "negative"
    
    return {
        "sentiment": sentiment,
        "score": score
    }

def perform_competitor_analysis_old(package_name, country):
    # Perform actual competitor analysis by fetching competitor apps
    competitors = []  # Placeholder for actual competitor URLs
    # Example logic: fetch competitors based on category or similar apps
    return {
        "top_competitors": competitors,
        "market_position": "Top 10 in category"  # This can be determined based on actual data
    }


def get_app_data_old(package_name):
    try:
        # Fetch app data
        app_data = app(package_name)
        
        # Extract required data
        installs = app_data.get('installs', 'N/A')  # Total installs
        rating = app_data.get('score', 0)  # Average rating
        review_count = app_data.get('ratings', 0)  # Total reviews

        # Calculate a rough estimate of uninstall rate (capped at 100%)
        if review_count > 0:
            uninstall_rate = max(0, (5 - rating) * (review_count / 1000000))  # Simple estimate capped
            uninstall_rate = min(uninstall_rate, 100)  # Ensure it's capped at 100%
        else:
            uninstall_rate = 'N/A'

        return installs, uninstall_rate, rating, review_count
    except Exception as e:
        print(f"Error fetching app data for {package_name}: {e}")
        return None, None, None, None

# --------------------Keyword Difficulty Helper------------------
def parse_installs(installs_str):
    """
    "10,000,000+" -> 10000000
    None -> 0
    """
    if not installs_str:
        return 0
    s = str(installs_str).replace(",", "").replace("+", "").strip()
    try:
        return int(s)
    except:
        return 0

def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))

def log_norm(value, min_v, max_v):
    """
    Normalize log10(value) into 0..1 range.
    """
    if value <= 0:
        return 0.0
    lv = math.log10(value)
    return clamp((lv - min_v) / (max_v - min_v))

def app_strength_score(installs, reviews, rating):
    installs_s = log_norm(installs, min_v=3, max_v=10)
    reviews_s  = log_norm(reviews,  min_v=1, max_v=9)
    rating_s   = clamp((rating or 0.0) / 5.0)

    strength = (0.45 * installs_s) + (0.45 * reviews_s) + (0.10 * rating_s)
    return clamp(strength)

def serp_saturation_score(result_count, max_results=100):
    if result_count <= 0:
        return 0.0
    return clamp(result_count / float(max_results))

def calculate_keyword_difficulty_google(keyword, country):
    
    lib_country = (country or "US").lower()

    # 1) Fetch SERP
    try:
        results = search(keyword, lang="en", country=lib_country) or []
        results = results[:100]
    except Exception:
        # fallback to US for problematic geos (EU/GDPR)
        lib_country = "us"
        results = (search(keyword, lang="en", country="us") or [])[:100]

    # 2) Score apps
    apps = []
    strengths = []

    for r in results:
        app_id = r.get("appId")
        if not app_id:
            continue

        try:
            d = app(app_id, lang="en", country=lib_country)
        except Exception:
            # per-app fallback
            try:
                d = app(app_id, lang="en", country="us")
            except Exception:
                continue

        installs = parse_installs(d.get("installs"))
        rating = float(d.get("score") or 0.0)
        reviews = int(d.get("ratings") or 0)

        strength = app_strength_score(installs, reviews, rating)
        strengths.append(strength)

        apps.append({
            "app_name": d.get("title"),
            "package_name": app_id,
            "installs": d.get("installs"),
            "rating": rating,
            "reviews": reviews,
            "strength_0_1": round(strength, 4),
        })

    if not strengths:
        return {
            "keyword": keyword,
            "country": country,
            "difficulty_score": 0.0,
            "components": {"avg_strength": 0, "serp_saturation": 0},
            "apps_analyzed": [],
        }

    # Using top 20 apps
    strengths_sorted = sorted(strengths, reverse=True)
    top_n = strengths_sorted[:20]
    avg_strength = sum(top_n) / len(top_n)

    saturation = serp_saturation_score(len(results), max_results=100)

    # Final score
    difficulty_0_1 = clamp((0.80 * avg_strength) + (0.20 * saturation))

    return {
        "keyword": keyword,
        "country": country,
        "difficulty_score": round(difficulty_0_1 * 100, 2),
        "components": {
            "avg_strength_top20": round(avg_strength, 4),
            "serp_saturation": round(saturation, 4),
        },
        "apps_analyzed": apps[:50],
    }
# ----------------------------------------------------------------------