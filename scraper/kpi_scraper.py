# scraper/kpi_scraper.py

from google_play_scraper import app

def fetch_app_data(package_name):
    # Scraping app data from Google Play Store
    result = app(package_name)

    app_data = {
        'average_rating': result['score'],
        'ratings_count': result['ratingCount'],
        'installs': result['installs'].replace('+', '').replace(',', ''),  # Clean install count
        'developer': result['developer'],
        'last_updated': result['updated'],
        'description': result['description'],
        'version': result['version'],
        'revenue': result.get('revenue', 0),  # Add this if available
        # Other relevant fields can be added as necessary
    }
    return app_data
