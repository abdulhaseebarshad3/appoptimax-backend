# scraper/serializers.py
from rest_framework import serializers
from rest_framework import serializers
from rest_framework import serializers

from rest_framework import serializers

class KPIRequestSerializer(serializers.Serializer):
    package_name = serializers.CharField(required=True)


class AppDataSerializer(serializers.Serializer):
    package_name = serializers.CharField(max_length=255)
    country = serializers.CharField(max_length=3)


class PackageSerializer(serializers.Serializer):
    package_name = serializers.CharField(max_length=255)
    country = serializers.CharField(max_length=3)  # ISO 3166-1 alpha-3 code

class SearchSerializer(serializers.Serializer):
    query = serializers.CharField(max_length=255)
    country = serializers.CharField(max_length=3)  # ISO 3166-1 alpha-3 code

class KeywordSearchSerializer(serializers.Serializer):
    keyword = serializers.CharField(max_length=255)
    country = serializers.CharField(max_length=3)  # ISO 3166-1 alpha-3 code
