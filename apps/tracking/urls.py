from django.urls import path

from .views import (
    bus_status,
    driver_delay,
    driver_end_trip,
    driver_ping,
    driver_simulate,
    driver_start_trip,
    fleet_status,
    my_bus_status,
)

urlpatterns = [
    path('my-bus/', my_bus_status, name='tracking-my-bus'),
    path('fleet/', fleet_status, name='tracking-fleet'),
    path('bus/<int:bus_id>/', bus_status, name='tracking-bus'),
    path('ping/', driver_ping, name='tracking-ping'),
    path('trip/start/', driver_start_trip, name='tracking-trip-start'),
    path('trip/end/', driver_end_trip, name='tracking-trip-end'),
    path('simulate/', driver_simulate, name='tracking-simulate'),
    path('delay/', driver_delay, name='tracking-delay'),
]
