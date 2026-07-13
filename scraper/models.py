from django.db import models
from django.utils import timezone

class Platform(models.Model):
    name = models.CharField(max_length=50)  # 'iOS' or 'Android'
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

class AppData(models.Model):
    platform = models.ForeignKey(Platform, on_delete=models.CASCADE)
    # Android specific fields
    package_name = models.CharField(max_length=255, null=True, blank=True)  # Android package name
    # iOS specific fields
    app_id = models.CharField(max_length=255, null=True, blank=True)  # iOS App Store ID
    bundle_id = models.CharField(max_length=255, null=True, blank=True)  # iOS bundle ID
    
    # Common fields for both platforms
    title = models.CharField(max_length=255)
    description = models.TextField()
    developer = models.CharField(max_length=255)
    developer_id = models.CharField(max_length=255)
    genre = models.CharField(max_length=255)
    genre_id = models.CharField(max_length=255)
    icon = models.URLField()
    url = models.URLField()
    content_rating = models.CharField(max_length=50)
    size = models.CharField(max_length=50)
    installs = models.CharField(max_length=50)
    min_installs = models.BigIntegerField()
    max_installs = models.BigIntegerField()
    score = models.FloatField()
    price = models.DecimalField(max_digits=10, decimal_places=2)
    free = models.BooleanField()
    currency = models.CharField(max_length=10)
    price_text = models.CharField(max_length=50)
    offers_in_app_purchases = models.BooleanField()
    version = models.CharField(max_length=50)
    updated = models.DateTimeField()
    release_date = models.DateField()
    last_updated = models.DateTimeField(auto_now=True)
    data_fetched_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['package_name']),
            models.Index(fields=['app_id']),
            models.Index(fields=['bundle_id']),
            models.Index(fields=['genre']),
            models.Index(fields=['developer']),
        ]
        unique_together = [
            ('platform', 'package_name'),
            ('platform', 'app_id'),
            ('platform', 'bundle_id'),
        ]
    def to_dict(self):
        return {
            "package_name": self.package_name,
            "app_id": self.app_id,
            "bundle_id": self.bundle_id,
            "title": self.title,
            "description": self.description,
            "developer": self.developer,
            "developer_id": self.developer_id,
            "genre": self.genre,
            "genre_id": self.genre_id,
            "icon": self.icon,
            "url": self.url,
            "content_rating": self.content_rating,
            "size": self.size,
            "installs": self.installs,
            "min_installs": self.min_installs,
            "max_installs": self.max_installs,
            "score": self.score,
            "price": float(self.price),  # Decimal needs conversion
            "free": self.free,
            "currency": self.currency,
            "price_text": self.price_text,
            "offers_in_app_purchases": self.offers_in_app_purchases,
            "version": self.version,
            "updated": self.updated.isoformat() if self.updated else None,
            "release_date": self.release_date.isoformat() if self.release_date else None,
            "last_updated": self.last_updated.isoformat() if self.last_updated else None,
            "platform": self.platform.name if self.platform else None
        }
    def __str__(self):
        return f"{self.platform.name} - {self.title}"



class AppReview(models.Model):
    app = models.ForeignKey(AppData, on_delete=models.CASCADE, related_name='reviews')
    review_id = models.CharField(max_length=255)
    user_name = models.CharField(max_length=255)
    user_image = models.URLField()
    content = models.TextField()
    score = models.IntegerField()
    thumbs_up = models.IntegerField()
    review_date = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['app']),
            models.Index(fields=['review_date']),
        ]
        unique_together = ['app', 'review_id']

class AppPermission(models.Model):
    app = models.ForeignKey(AppData, on_delete=models.CASCADE, related_name='permissions')
    permission_name = models.CharField(max_length=255)
    category = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    fetched_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ['app', 'permission_name']

class KeywordData(models.Model):
    platform = models.ForeignKey(Platform, on_delete=models.CASCADE)
    keyword = models.CharField(max_length=255)
    country = models.CharField(max_length=2)
    search_volume = models.IntegerField()
    competition = models.FloatField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['keyword']),
            models.Index(fields=['country']),
        ]
        unique_together = ['platform', 'keyword', 'country']

class AppRanking(models.Model):
    RANKING_TYPES = (
        ('FREE', 'FREE'),
        ('PAID', 'PAID'),
        ('GROSSING', 'GROSSING'),
    )

    app = models.ForeignKey(AppData, on_delete=models.CASCADE, related_name='rankings')
    category = models.CharField(max_length=255)
    country = models.CharField(max_length=2)
    ranking_type = models.CharField(max_length=20, choices=RANKING_TYPES, default='FREE')
    rank = models.IntegerField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['app']),
            models.Index(fields=['category']),
            models.Index(fields=['country']),
            models.Index(fields=['ranking_type']),
        ]
        unique_together = ['app', 'category', 'country', 'ranking_type']

    def __str__(self):
        return f"{self.country}-{self.category}-{self.ranking_type} #{self.rank}: {self.app.title}"

class AppScreenshot(models.Model):
    app = models.ForeignKey(AppData, on_delete=models.CASCADE, related_name='screenshots')
    image_url = models.URLField()
    order = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['app']),
            models.Index(fields=['order']),
        ]
        ordering = ['order']

class AppUpdate(models.Model):
    app = models.ForeignKey(AppData, on_delete=models.CASCADE, related_name='updates')
    version = models.CharField(max_length=50)
    release_date = models.DateTimeField()
    release_notes = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['app']),
            models.Index(fields=['version']),
            models.Index(fields=['release_date']),
        ]
        ordering = ['-release_date']


class AppReviewAnalytics(models.Model):
    app = models.ForeignKey(AppData, on_delete=models.CASCADE, related_name='review_analytics')
    sentiment_analysis = models.JSONField()
    keywords = models.JSONField()
    suggestions = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    def to_dict(self):
        return {
            "sentiment_analysis": self.sentiment_analysis,
            "keywords": self.keywords,
            "suggestions": self.suggestions,
            "last_updated": self.last_updated
        }

class LocalizedAppData(models.Model):
    app = models.ForeignKey(AppData, on_delete=models.CASCADE)
    country = models.CharField(max_length=10)
    language = models.CharField(max_length=10)
    title = models.CharField(max_length=255)
    description = models.TextField()
    summary = models.TextField(null=True, blank=True)
    rating = models.FloatField()
    installs = models.CharField(max_length=50)
    screenshots = models.JSONField(default=list)
    icon_url = models.URLField()

    # ASO audit fields
    aso_keywords = models.JSONField(default=list)
    rating_analysis = models.JSONField(default=dict)
    screenshot_quality = models.JSONField(default=dict)
    review_sentiment = models.JSONField(default=dict)
    competitor_analysis = models.JSONField(default=dict)

    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('app', 'country')

    def to_dict(self):
        return {
            "localized_data": {
                "title": self.title,
                "description": self.description,
                "summary": self.summary,
                "rating": self.rating,
                "installs": self.installs,
                "screenshots": self.screenshots,
                "icon_url": self.icon_url,
            },
            "aso_audit": {
                "keywords": self.aso_keywords,
                "rating_analysis": self.rating_analysis,
                "screenshot_quality": self.screenshot_quality,
                "review_sentiment": self.review_sentiment,
                "competitor_analysis": self.competitor_analysis,
            }
        }


class CategoryKeyword(models.Model):
    platform = models.ForeignKey(Platform, on_delete=models.CASCADE)
    category_name = models.CharField(max_length=100)
    keywords = models.JSONField(default=list)
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('platform', 'category_name')
    
    def __str__(self):
        return f"{self.platform.name} - {self.category_name}"


class GoogleSuggestion(models.Model):
    keyword = models.CharField(max_length=255, unique=True)
    suggestions = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.keyword

class KeywordRelevance(models.Model):
    platform = models.ForeignKey(Platform, on_delete=models.CASCADE)
    keyword = models.CharField(max_length=255)
    country = models.CharField(max_length=10)
    app_name = models.CharField(max_length=255)
    package_name = models.CharField(max_length=255)
    keywords = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('platform', 'keyword', 'country', 'package_name')


class TrendingKeyword(models.Model):
    keyword = models.CharField(max_length=255)
    country_code = models.CharField(max_length=10)
    search_volume = models.IntegerField(default=0)
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('keyword', 'country_code')
        indexes = [
            models.Index(fields=['country_code', 'last_updated']),
            models.Index(fields=['keyword', 'country_code']),
        ]

    def __str__(self):
        return f"{self.keyword} - {self.country_code}"
