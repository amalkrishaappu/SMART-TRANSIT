from django.contrib import admin

from .models import BusLocationPing, BusTrip


@admin.register(BusTrip)
class BusTripAdmin(admin.ModelAdmin):
    list_display = ('bus', 'route', 'direction', 'status', 'delay_minutes', 'started_at', 'ended_at')
    list_filter = ('status', 'direction')


@admin.register(BusLocationPing)
class BusLocationPingAdmin(admin.ModelAdmin):
    list_display = ('bus', 'latitude', 'longitude', 'speed_kmh', 'source', 'recorded_at')
    list_filter = ('source',)
