from django.contrib import admin
from rest_framework_simplejwt.token_blacklist.admin import OutstandingTokenAdmin
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from .models import Profile

@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'is_email_verified')

# nice admin for token table + delete selected
class CustomTokenBlacklistAdmin(OutstandingTokenAdmin):
    actions = ["delete_selected"]

    def delete_selected(self, request, queryset):
        for token in queryset:
            token.delete()
    delete_selected.short_description = "Delete selected tokens"

admin.site.unregister(OutstandingToken)
admin.site.register(OutstandingToken, CustomTokenBlacklistAdmin)
