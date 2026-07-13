from django.db import models


class IOSAppData(models.Model):
    app_name = models.CharField(max_length=255)
    track_id = models.BigIntegerField(unique=True)
    data = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.app_name

class IOSAppDataAudit(models.Model):
    app_name = models.CharField(max_length=255)
    app_id = models.BigIntegerField()
    country = models.CharField(max_length=10, default="us")
    data = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("app_id", "country")

    def __str__(self):
        return f"{self.app_name} - {self.country}"

class IOSAppReview(models.Model):
    app_name = models.CharField(max_length=255)
    country = models.CharField(max_length=10)
    reviews = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('app_name', 'country')

    def __str__(self):
        return f"{self.app_name} - {self.country}"
    

class IOSAppSearchResult(models.Model):
    keyword = models.CharField(max_length=255)
    country = models.CharField(max_length=10, default='us')
    result_data = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('keyword', 'country')

    def __str__(self):
        return f"{self.keyword} ({self.country})"
    

class IOSAppPermission(models.Model):
    app_name = models.CharField(max_length=255)
    country = models.CharField(max_length=10, default='us')  # new
    permissions = models.JSONField()  # will contain {"app_privacy": {...}, "inferred_permissions": [...]}
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("app_name", "country")
        indexes = [
            models.Index(fields=["app_name", "country"]),
        ]

    def __str__(self):
        return f"{self.app_name} ({self.country.upper()})"


class IOSKeywordSearch(models.Model):
    keyword = models.CharField(max_length=255)
    country = models.CharField(max_length=10, default='us')
    results = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('keyword', 'country')

    def __str__(self):
        return f"{self.keyword} ({self.country})"
    

class IOSForecast(models.Model):
    app_id = models.CharField(max_length=255)
    app_name = models.CharField(max_length=255)
    forecast = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('app_id', 'app_name')

    def __str__(self):
        return f"Forecast - {self.app_name} ({self.app_id})"
    

class IOSAppReviewBatch(models.Model):
    app_id = models.BigIntegerField()
    app_name = models.CharField(max_length=255)
    country = models.CharField(max_length=10, default="us")
    reviews = models.JSONField(default=list)
    reviews_count = models.IntegerField(default=0)
    sentiment_analysis = models.JSONField(default=list)
    suggestions = models.JSONField(default=list)

    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("app_id", "country")
        indexes = [
            models.Index(fields=["app_id", "country"]),
            models.Index(fields=["country"]),
        ]

    def __str__(self):
        return f"{self.app_name} ({self.country})"


class IOSAnalyticsReport(models.Model):
    app_name = models.CharField(max_length=255)
    track_id = models.BigIntegerField()
    country_code = models.CharField(max_length=10)
    data = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = (("track_id", "country_code"),)
        indexes = [
            models.Index(fields=["track_id", "country_code"]),
            models.Index(fields=["app_name"]),
        ]

    def __str__(self):
        return f"{self.app_name} ({self.country_code})"


class AppleKeywordRelevance(models.Model):
    keyword = models.CharField(max_length=255)
    country = models.CharField(max_length=10, default="us")
    data = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = (("keyword", "country"),)
        indexes = [
            models.Index(fields=["keyword", "country"]),
        ]

    def __str__(self):
        return f"{self.keyword} ({self.country})"


class AppleTrendingApps(models.Model):
    country_code = models.CharField(max_length=10, unique=True)
    limit = models.PositiveIntegerField(default=200)
    data = models.JSONField()
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["country_code"]),
        ]

    def __str__(self):
        return f"Trending ({self.country_code.upper()})"