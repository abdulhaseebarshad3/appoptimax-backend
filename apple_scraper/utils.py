import requests
from app_store_scraper import AppStore
import re
import nltk
from nltk import download as nltk_download
from nltk.corpus import stopwords
from nltk.tokenize import word_tokenize
from collections import Counter
from textblob import TextBlob
from googletrans import Translator
from bs4 import BeautifulSoup
import math
from urllib.parse import quote_plus

try:
    nltk_download('punkt')
    nltk_download('stopwords')
except Exception as e:
    print("Error downloading NLTK data:", e)

def fetch_ios_app_data(app_name):
    url = f"https://itunes.apple.com/search?term={app_name}&entity=software"
    response = requests.get(url)
    response.raise_for_status()
    data = response.json()
    
    if data['resultCount'] == 0:
        return None

    app = data['results'][0]
    return {
        'trackName': app.get('trackName'),
        'bundleId': app.get('bundleId'),
        'sellerName': app.get('sellerName'),
        'releaseDate': app.get('releaseDate'),
        'averageUserRating': app.get('averageUserRating'),
        'userRatingCount': app.get('userRatingCount'),
        'description': app.get('description'),
        'formattedPrice': app.get('formattedPrice'),
        'primaryGenreName': app.get('primaryGenreName'),
        'genres': app.get('genres'),
        'trackViewUrl': app.get('trackViewUrl'),
        'artworkUrl100': app.get('artworkUrl100'),
        'artworkUrl512': app.get('artworkUrl512'),
        'trackId': app.get('trackId'),
        'releaseNotes': app.get('releaseNotes'),
        'version': app.get('version'),
        'languageCodesISO2A': app.get('languageCodesISO2A'),
        'contentAdvisoryRating': app.get('contentAdvisoryRating'),
        'fileSizeBytes': app.get('fileSizeBytes'),
        'currentVersionReleaseDate': app.get('currentVersionReleaseDate'),
        'trackCensoredName': app.get('trackCensoredName'),
        'trackContentRating': app.get('trackContentRating'),
        'screenshotUrls': app.get('screenshotUrls'),
        'ipadScreenshotUrls': app.get('ipadScreenshotUrls'),
        'appStoreUrl': app.get('trackViewUrl'),
        'releaseDateFormatted': app.get('releaseDate').split('T')[0],
        'lastUpdatedFormatted': app.get('currentVersionReleaseDate').split('T')[0],
        'price': app.get('formattedPrice'),
        'isFree': app.get('formattedPrice') == 'Free'
    }

def get_app_info_from_name(app_name, country):
    """
    Utility to fetch app info (name + id) from iTunes API.
    """
    url = f"https://itunes.apple.com/search?term={app_name}&entity=software&country={country}"
    try:
        response = requests.get(url)
        data = response.json()
        if data['resultCount'] > 0:
            result = data['results'][0]
            return {
                'app_name': result['trackName'],
                'app_id': result['trackId']
            }
        else:
            return None
    except Exception as e:
        print(f"Error fetching app info: {e}")
        return None

def fetch_ios_app_reviews(app_name, country):
    app_info = get_app_info_from_name(app_name, country)
    if not app_info:
        raise ValueError("Could not find app ID for the given app name")

    app_id = app_info['app_id']
    url = f"https://itunes.apple.com/{country}/rss/customerreviews/id={app_id}/sortby=mostrecent/json"
    
    try:
        response = requests.get(url)
        data = response.json()
        entries = data.get("feed", {}).get("entry", [])
        if not entries or len(entries) < 2:
            return []  # No reviews found

        reviews = []
        for entry in entries[1:]:  # Skip the first one (app metadata)
            reviews.append({
                "author": entry["author"]["name"]["label"],
                "title": entry["title"]["label"],
                "content": entry["content"]["label"],
                "rating": int(entry["im:rating"]["label"]),
                "version": entry["im:version"]["label"],
                "updated": entry["updated"]["label"]
            })

        return reviews
    except Exception as e:
        print(f"Error fetching reviews: {e}")
        return []


def extract_keywords(text):
    # Convert text to lowercase
    text = text.lower()
    
    # Remove URLs, special characters, and numbers
    text = re.sub(r'http\S+', '', text)  # Remove URLs
    text = re.sub(r'[^a-z\s]', '', text)  # Remove non-alphabetic characters (special chars & numbers)
    
    # Tokenize the text
    words = word_tokenize(text)
    
    # Remove stopwords
    stop_words = set(stopwords.words('english'))
    words = [word for word in words if word not in stop_words]
    
    # Get the most common words (keywords)
    word_counts = Counter(words)
    
    # Get the top 5 most common keywords
    keywords = [word for word, count in word_counts.most_common(5)]
    
    return keywords

def analyze_sentiment(text):
    # Use TextBlob for basic sentiment analysis
    blob = TextBlob(text)
    sentiment_score = blob.sentiment.polarity  # Value between -1 (negative) and 1 (positive)
    sentiment = "positive" if sentiment_score > 0 else "negative" if sentiment_score < 0 else "neutral"
    return sentiment, round(sentiment_score * 100, 2)  # Return sentiment and score as a percentage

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
    return language_map.get(country, "en")

STOPWORDS = set([
    "a", "an", "the", "and", "or", "but", "if", "then", "else", "for", "from", "in", "on", "at", "by", "with", "about", 
    "against", "between", "into", "through", "during", "before", "after", "above", "below", "to", "of", "off", "over", "under",
    "again", "further", "then", "once", "here", "there", "when", "where", "why", "how", "all", "any", "both", "each", "few", 
    "more", "most", "other", "some", "such", "no", "nor", "not", "only", "own", "same", "so", "than", "too", "very", "s", "t", 
    "can", "will", "just", "don", "should", "now", "a", "an", "the", "i", "me", "my", "mine", "you", "your", "yours", "he", "him",
    "his", "she", "her", "hers", "it", "its", "we", "us", "our", "ours", "they", "them", "their", "theirs", "who", "whom", "whose",
    "and", "but", "or", "nor", "for", "so", "yet", "either", "neither", "both", "than", "that", "as", "while", "although", "because",
    "if", "unless", "whether", "in", "on", "at", "to", "of", "from", "by", "about", "as", "with", "between", "over", "under", "above",
    "below", "across", "through", "during", "before", "after", "against", "without", "within", "is", "are", "was", "were", "be",
    "been", "being", "have", "has", "had", "do", "does", "did", "will", "shall", "can", "could", "may", "might", "must", "ought",
    "need", "very", "too", "just", "only", "also", "even", "still", "yet", "then", "now", "here", "there", "back", "forward", "further",
    "more", "less", "once", "again", "oh", "ah", "uh", "hmm", "wow", "yay", "oops", "hey", "alas", "some", "any", "no", "none", "all",
    "most", "few", "several", "many", "much", "each", "every", "either", "neither", "a lot", "this", "that", "these", "those", "which",
    "what", "where", "when", "how", "why", "what", "how", "whoever", "whatever", "whenever", "wherever", "whichever", "one", "two",
    "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen", "twenty", "there", "here", "back", "up", "down", "out", "in", "off", "over", "under", "along",
    "despite", "since", "let", "us", "let’s", "got", "get", "gotta", "gonna", "wanna", "have to", "used to", "be able to", "he's",
    "she's", "it's", "they're", "we're", "you're", "who's", "what's", "where's", "when's", "how's", "let's", "ain't", "won't", "can't",
    "doesn't", "don't", "didn't", "even", "just", "only", "merely", "simply", "actually", "really", "truly", "especially", "particularly",
])

def fetch_itunes_app_by_name(app_name: str, country_code: str) -> dict | None:
    """
    Returns the FIRST app dict from iTunes Search API for the given term + country.
    """
    country = (country_code or "us").lower()
    url = f"https://itunes.apple.com/{country}/search"
    params = {"term": app_name, "entity": "software", "limit": 1}
    r = requests.get(url, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()
    if data.get("resultCount", 0) > 0:
        return data["results"][0]
    return None

def fetch_itunes_app_by_id(track_id: int | str, country_code: str) -> dict | None:
    """
    Lookup by trackId for the given country.
    """
    country = (country_code or "us").lower()
    url = f"https://itunes.apple.com/{country}/lookup"
    params = {"id": track_id}
    r = requests.get(url, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()
    if data.get("resultCount", 0) > 0:
        return data["results"][0]
    return None

def compute_kpis(app: dict) -> dict:
    """
    Compute the same KPIs you had before, from the iTunes app dict.
    """
    user_rating_count = app.get("userRatingCount", 0) or 0
    average_user_rating = app.get("averageUserRating", 0) or 0.0

    # Assumptions (same as your previous code)
    review_to_install_ratio = 0.02
    estimated_installs = user_rating_count / review_to_install_ratio if review_to_install_ratio else 0

    DAU = estimated_installs * 0.05
    MAU = estimated_installs * 0.20

    retention_rate = 70
    churn_rate = 100 - retention_rate
    LTV = average_user_rating * 100
    ARPU = (LTV / estimated_installs) if estimated_installs else 0
    UAC = 10
    avg_session_duration = 10  # minutes

    uninstall_rate_yearly = 0.30
    estimated_uninstalls_yearly = estimated_installs * uninstall_rate_yearly
    uninstall_rate_monthly = uninstall_rate_yearly / 12
    estimated_uninstalls_monthly = estimated_installs * uninstall_rate_monthly

    return {
        "estimated_installs": int(estimated_installs),
        "DAU": int(DAU),
        "MAU": int(MAU),
        "retention_rate": retention_rate,
        "churn_rate": churn_rate,
        "LTV": round(LTV, 2),
        "ARPU": round(ARPU, 4),
        "UAC": UAC,
        "avg_session_duration": avg_session_duration,
        "estimated_uninstalls_yearly": int(estimated_uninstalls_yearly),
        "estimated_uninstalls_monthly": int(estimated_uninstalls_monthly),
        "uninstall_rate_yearly": uninstall_rate_yearly * 100,
        "uninstall_rate_monthly": uninstall_rate_monthly * 100,
    }


def fetch_app_description(app_id: int | str, country: str = "us") -> str:
    country = (country or "us").lower()
    url = f"https://itunes.apple.com/{country}/lookup"
    params = {"id": app_id}
    r = requests.get(url, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()
    if data.get("resultCount", 0) > 0:
        return data["results"][0].get("description", "") or ""
    return ""

def extract_keywords_with_scores(text: str, top_n: int = 10) -> list[tuple[str, float]]:
    """
    Lightweight keyword scoring: frequency normalized by doc length,
    minus a small penalty if length < 3, ignore STOPWORDS.
    """
    if not text:
        return []
    # clean
    lowered = text.lower()
    lowered = re.sub(r"http\S+", "", lowered)
    lowered = re.sub(r"[^a-z\s]", " ", lowered)
    tokens = [t for t in lowered.split() if t and t not in STOPWORDS and len(t) > 2]

    if not tokens:
        return []

    freq = Counter(tokens)
    total = sum(freq.values())

    # simple normalized score
    items = []
    for k, v in freq.most_common():
        score = v / total
        items.append((k, round(float(score), 6)))

    return items[:top_n]


def fetch_trending_apps(country_code: str = "us", limit: int = 200) -> list[dict]:
    """
    Fetches top free applications RSS for a given Apple country storefront.
    Returns a list of dictionaries with: name, category, developer, link, icon.
    """
    country_code = (country_code or "us").lower()
    try:
        # Apple allows up to 200
        limit = max(1, min(int(limit or 200), 200))
    except Exception:
        limit = 200

    url = f"https://itunes.apple.com/{country_code}/rss/topfreeapplications/limit={limit}/json"

    try:
        resp = requests.get(url, timeout=20)
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return []

    entries = data.get("feed", {}).get("entry", [])
    if not entries:
        return []

    trending_apps: list[dict] = []
    for entry in entries:
        try:
            name = entry.get("im:name", {}).get("label", "")
            category = entry.get("category", {}).get("attributes", {}).get("label", "")
            developer = entry.get("im:artist", {}).get("label", "")

            link_field = entry.get("link")
            if isinstance(link_field, list):
                link = link_field[0].get("attributes", {}).get("href", "")
            else:
                link = (link_field or {}).get("attributes", {}).get("href", "")

            # pick largest image if available
            images = entry.get("im:image", [])
            icon = images[-1]["label"] if images else ""

            trending_apps.append({
                "name": name,
                "category": category,
                "developer": developer,
                "link": link,
                "icon": icon,
            })
        except Exception:
            # skip malformed items
            continue

    return trending_apps


def itunes_search_app(app_name: str, country: str = "us") -> dict | None:
    """
    Use iTunes Search API to get the first matching app’s metadata.
    Returns the dict for the first result or None.
    """
    country = (country or "us").lower()
    url = f"https://itunes.apple.com/search?term={requests.utils.quote(app_name)}&entity=software&country={country}"
    try:
        resp = requests.get(url, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        if data.get("resultCount", 0) > 0:
            return data["results"][0]
        return None
    except Exception:
        return None
    

PRIVACY_SECTION_HEADERS = {
    "Data Used to Track You": "used_to_track",
    "Data Linked to You": "linked_to_you",
    "Data Not Linked to You": "not_linked_to_you",
}

def parse_app_privacy(track_view_url: str) -> dict:
    """
    Scrape the App Store web page and try to extract the App Privacy “nutrition labels”.
    Returns a dict: {"used_to_track": [...], "linked_to_you": [...], "not_linked_to_you": [...]}
    Each list contains high-level data categories like "Location", "Contact Info", etc.
    """
    result = {v: [] for v in PRIVACY_SECTION_HEADERS.values()}
    try:
        r = requests.get(track_view_url, timeout=25)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")

        # Find the “App Privacy” container by header text
        # This is defensive: Apple’s markup changes; we search by headings.
        headings = soup.find_all(["h2", "h3"])
        for h in headings:
            heading_text = (h.get_text(strip=True) or "").lower()
            # find a known section title close to lists/pills
            for label, key in PRIVACY_SECTION_HEADERS.items():
                if label.lower() in heading_text:
                    # gather items under this section: look for nearby lists, badges or chips
                    section_items = []

                    # Strategy 1: next sibling lists
                    sib = h.find_next_sibling()
                    limit_hops = 6
                    hops = 0
                    while sib and hops < limit_hops:
                        # collect chips/pills/list items text
                        for sel in [
                            ("li", None),
                            ("span", {"class": re.compile(r"(we-badge|pill|chip)", re.I)}),
                            ("div", {"class": re.compile(r"(we-badge|pill|chip)", re.I)}),
                        ]:
                            for el in sib.find_all(sel[0], sel[1]) if hasattr(sib, "find_all") else []:
                                txt = el.get_text(" ", strip=True)
                                if txt and txt not in section_items and len(txt) < 80:
                                    section_items.append(txt)
                        sib = sib.find_next_sibling()
                        hops += 1

                    # Strategy 2: scan a limited region after header if nothing found
                    if not section_items:
                        region = h.find_parent()
                        if region:
                            for el in region.find_all(["li", "span", "div"], limit=120):
                                txt = el.get_text(" ", strip=True)
                                if txt and any(k.lower() in txt.lower() for k in
                                               ["location", "contact", "identifiers", "usage", "diagnostics", "health", "financial"]):
                                    if txt not in section_items and len(txt) < 80:
                                        section_items.append(txt)

                    # Normalize items (keep only the high-level category words)
                    cleaned = []
                    for item in section_items:
                        # keep short tokens like "Location", "Contact Info", "Identifiers"
                        token = item.split("•")[0].strip()
                        if 2 <= len(token) <= 40 and token not in cleaned:
                            cleaned.append(token)

                    result[key] = cleaned
        return result
    except Exception:
        return result
    
PERMISSION_KEYWORDS = {
    "camera": ["camera", "photo capture", "scan qr", "scan barcode"],
    "microphone": ["microphone", "voice message", "audio record", "voice call"],
    "photos": ["photos", "photo library", "gallery"],
    "location": ["location", "gps", "nearby", "map", "share your location"],
    "bluetooth": ["bluetooth", "bt"],
    "contacts": ["contacts", "address book"],
    "calendar": ["calendar", "events"],
    "reminders": ["reminders"],
    "health": ["health", "healthkit"],
    "motion": ["motion", "accelerometer", "pedometer"],
    "siri": ["siri"],
    "homekit": ["homekit", "home automation"],
    "speech_recognition": ["speech recognition", "stt"],
    "media_library": ["music library", "media library"],
    "files": ["files", "file access", "document picker"],
    "notifications": ["notifications", "push notifications", "alerts"],
}

def infer_permissions_from_description(description: str) -> list[str]:
    """
    Heuristic: inspect the app description for hints of capabilities
    that typically require iOS permission prompts.
    """
    desc = (description or "").lower()
    found = set()
    for perm, phrases in PERMISSION_KEYWORDS.items():
        if any(p in desc for p in phrases):
            found.add(perm)
    # Present in a friendlier style
    pretty_names = {
        "camera": "Camera",
        "microphone": "Microphone",
        "photos": "Photos Library",
        "location": "Location",
        "bluetooth": "Bluetooth",
        "contacts": "Contacts",
        "calendar": "Calendar",
        "reminders": "Reminders",
        "health": "Health",
        "motion": "Motion & Fitness",
        "siri": "Siri",
        "homekit": "HomeKit",
        "speech_recognition": "Speech Recognition",
        "media_library": "Media & Music Library",
        "files": "Files & Document Access",
        "notifications": "Push Notifications",
    }
    return [pretty_names.get(x, x) for x in sorted(found)]

FRESH_DAYS = 15
DEFAULT_COUNTRY = "us"

def _normalize_country(country: str) -> str:
    if not country:
        return DEFAULT_COUNTRY
    return country.strip().lower()


def _extract_screenshots_payload(raw_data: dict) -> list[dict]:
    out = []
    for item in (raw_data.get("results") or []):
        title = item.get("trackName") or item.get("trackCensoredName") or ""
        if not title:
            continue

        iphone = item.get("screenshotUrls") or []
        ipad = item.get("ipadScreenshotUrls") or []
        tv = item.get("appletvScreenshotUrls") or []

        if not iphone and not ipad and not tv:
            continue

        out.append({
            "trackId": item.get("trackId"),
            "bundleId": item.get("bundleId"),
            "title": title,
            "icon": item.get("artworkUrl100") or item.get("artworkUrl60") or item.get("artworkUrl512"),
            "trackViewUrl": item.get("trackViewUrl"),
            "screenshots": {
                "iphone": iphone,
                "ipad": ipad,
                "appletv": tv,
            }
        })
    return out

# ------------------------Apple Keyword Difficulty Helpers-----------------------
def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))

def log_norm(value, min_v, max_v):
    if value <= 0:
        return 0.0
    lv = math.log10(value)
    return clamp((lv - min_v) / (max_v - min_v))

def _apple_fetch_search(keyword, country_code):
    term = quote_plus(keyword.strip())
    url = f"https://itunes.apple.com/search?term={term}&entity=software&country={country_code.lower()}&limit=50"
    r = requests.get(url, timeout=12)
    if r.status_code != 200:
        return None
    return r.json()

def apple_app_strength(rating_count, rating):
    """
    Apple has no installs. Using:
    - rating_count (log scaled) as competition proxy
    - rating as quality proxy
    returns 0..1
    Typical rating_count can range from 0..millions
    """
    count_s = log_norm(int(rating_count or 0), min_v=1, max_v=7)  # 10..10,000,000
    rating_s = clamp(float(rating or 0.0) / 5.0)
    strength = (0.75 * count_s) + (0.25 * rating_s)
    return clamp(strength)

def serp_saturation_score(result_count, max_results=50):
    return clamp((result_count or 0) / float(max_results))

def calculate_keyword_difficulty_apple(keyword, country):
    c = (country or "US").upper()

    # Try requested country, fallback to US if error/empty
    data = _apple_fetch_search(keyword, c)
    if not data or not data.get("results"):
        c = "US"
        data = _apple_fetch_search(keyword, "US") or {"resultCount": 0, "results": []}

    results = data.get("results") or []
    result_count = int(data.get("resultCount") or len(results) or 0)

    strengths = []
    apps = []

    for item in results[:50]:
        title = item.get("trackName") or item.get("trackCensoredName")
        if not title:
            continue

        rating = item.get("averageUserRating") or item.get("averageUserRatingForCurrentVersion") or 0.0
        rating_count = item.get("userRatingCount") or item.get("userRatingCountForCurrentVersion") or 0

        strength = apple_app_strength(rating_count, rating)
        strengths.append(strength)

        apps.append({
            "app_name": title,
            "trackId": item.get("trackId"),
            "bundleId": item.get("bundleId"),
            "trackViewUrl": item.get("trackViewUrl"),
            "rating": float(rating or 0.0),
            "rating_count": int(rating_count or 0),
            "strength_0_1": round(strength, 4),
        })

    if not strengths:
        return {
            "keyword": keyword,
            "country": c,
            "difficulty_score": 0.0,
            "components": {"avg_strength": 0, "serp_saturation": 0},
            "apps_analyzed": [],
        }

    strengths_sorted = sorted(strengths, reverse=True)
    top_n = strengths_sorted[:20]
    avg_strength = sum(top_n) / len(top_n)

    saturation = serp_saturation_score(result_count, max_results=50)

    # Apple final score
    difficulty_0_1 = clamp((0.85 * avg_strength) + (0.15 * saturation))

    return {
        "keyword": keyword,
        "country": c,
        "difficulty_score": round(difficulty_0_1 * 100, 2),
        "components": {
            "avg_strength_top20": round(avg_strength, 4),
            "serp_saturation": round(saturation, 4),
            "result_count": result_count,
        },
        "apps_analyzed": apps[:50],
    }

# ------------------------------------------------------------------------------