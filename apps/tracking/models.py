from django.db import models


class BusTrip(models.Model):
    """One running or finished journey for a college bus."""

    DIRECTION_CHOICES = [
        ('TO_COLLEGE', 'Morning trip toward college'),
        ('FROM_COLLEGE', 'Evening trip returning from college'),
    ]
    STATUS_CHOICES = [
        ('EN_ROUTE', 'En route'),
        ('DELAYED', 'Delayed'),
        ('COMPLETED', 'Completed'),
    ]

    bus = models.ForeignKey('fleet.Bus', on_delete=models.CASCADE, related_name='trips')
    route = models.ForeignKey('routes.Route', on_delete=models.PROTECT, related_name='trips')
    driver = models.ForeignKey(
        'accounts.DriverProfile', on_delete=models.SET_NULL, null=True, blank=True, related_name='trips'
    )
    direction = models.CharField(max_length=20, choices=DIRECTION_CHOICES, default='TO_COLLEGE')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='EN_ROUTE', db_index=True)
    delay_minutes = models.PositiveIntegerField(default=0)
    delay_reason = models.TextField(blank=True, default='')
    # Fractional index along the route stops. 0 is the first stop.
    route_progress = models.FloatField(default=0)
    approach_notified = models.JSONField(default=list, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f"{self.bus.bus_number} {self.get_direction_display()} ({self.status})"


class BusLocationPing(models.Model):
    """A single GPS or simulated position report for a bus."""

    SOURCE_CHOICES = [
        ('GPS', 'Driver phone GPS'),
        ('SIMULATION', 'Route simulation'),
    ]

    bus = models.ForeignKey('fleet.Bus', on_delete=models.CASCADE, related_name='location_pings')
    trip = models.ForeignKey(BusTrip, on_delete=models.SET_NULL, null=True, blank=True, related_name='pings')
    latitude = models.DecimalField(max_digits=10, decimal_places=7)
    longitude = models.DecimalField(max_digits=11, decimal_places=7)
    speed_kmh = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    heading = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default='GPS')
    recorded_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-recorded_at']
        indexes = [
            models.Index(fields=['bus', '-recorded_at']),
        ]

    def __str__(self):
        return f"{self.bus.bus_number} @ {self.latitude},{self.longitude}"
