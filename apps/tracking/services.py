from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from apps.fleet.models import StudentBusAssignment
from apps.notifications.services import send_notification
from apps.routes.models import BusStop, Route

from .geo import (
    eta_minutes,
    has_passed_stop,
    point_at_progress,
    project_progress,
    remaining_km,
    upcoming_stop_index,
)
from .models import BusLocationPing, BusTrip

ACTIVE_STATUSES = ('EN_ROUTE', 'DELAYED')
FRESH_SECONDS = 180
APPROACH_KM = 0.7


def route_for_bus(bus):
    """Route used by the largest group of active passengers on this bus."""
    route_id = (
        StudentBusAssignment.objects.filter(bus=bus, status='ACTIVE')
        .values('route_id')
        .annotate(total=Count('id'))
        .order_by('-total')
        .values_list('route_id', flat=True)
        .first()
    )
    if not route_id:
        return None
    return Route.objects.filter(id=route_id, is_active=True).first()


def active_trip(bus):
    return (
        BusTrip.objects.filter(bus=bus, status__in=ACTIVE_STATUSES)
        .select_related('route', 'driver')
        .order_by('-started_at')
        .first()
    )


def latest_ping(bus):
    return BusLocationPing.objects.filter(bus=bus).order_by('-recorded_at').first()


def stop_rows(route):
    stops = list(route.stops.all().order_by('stop_sequence'))
    coordinates = [(float(stop.latitude), float(stop.longitude)) for stop in stops]
    return stops, coordinates


def _prune_pings(bus):
    stale_ids = list(
        BusLocationPing.objects.filter(bus=bus).order_by('-id').values_list('id', flat=True)[200:]
    )
    if stale_ids:
        BusLocationPing.objects.filter(id__in=stale_ids).delete()


def record_ping(bus, latitude, longitude, speed_kmh=0, heading=None, source='GPS', trip=None):
    ping = BusLocationPing.objects.create(
        bus=bus,
        trip=trip,
        latitude=latitude,
        longitude=longitude,
        speed_kmh=speed_kmh or 0,
        heading=heading,
        source=source,
    )
    _prune_pings(bus)
    if trip and trip.status in ACTIVE_STATUSES:
        stops, coordinates = stop_rows(trip.route)
        if len(coordinates) >= 2:
            trip.route_progress = project_progress(float(latitude), float(longitude), coordinates)
            trip.save(update_fields=['route_progress'])
        check_approach_notifications(trip, stops, coordinates, float(speed_kmh or 0))
    return ping


def start_trip(bus, driver, direction):
    route = route_for_bus(bus)
    if route is None:
        raise ValueError('This bus has no students on an active route yet.')
    stops, coordinates = stop_rows(route)
    if len(stops) < 2:
        raise ValueError('The route needs at least two stops before a trip can start.')

    now = timezone.now()
    BusTrip.objects.filter(bus=bus, status__in=ACTIVE_STATUSES).update(status='COMPLETED', ended_at=now)

    progress = 0.0 if direction == 'TO_COLLEGE' else float(len(stops) - 1)
    trip = BusTrip.objects.create(
        bus=bus,
        route=route,
        driver=driver,
        direction=direction,
        status='EN_ROUTE',
        route_progress=progress,
    )
    latitude, longitude = point_at_progress(coordinates, progress)
    record_ping(bus, latitude, longitude, speed_kmh=0, source='SIMULATION', trip=trip)
    notify_bus_audience(
        bus,
        title=f'{bus.bus_number} has departed',
        message=(
            f'{bus.bus_number} has started the {trip.get_direction_display().lower()} '
            f'on {route.route_name}. Open your dashboard to follow the live location and arrival estimate.'
        ),
        notification_type='GENERAL',
        priority='NORMAL',
        include_driver=False,
    )
    return trip


def end_trip(bus):
    trip = active_trip(bus)
    if not trip:
        raise ValueError('This bus does not have a trip in progress.')
    trip.status = 'COMPLETED'
    trip.ended_at = timezone.now()
    trip.save(update_fields=['status', 'ended_at'])
    notify_bus_audience(
        bus,
        title=f'{bus.bus_number} trip completed',
        message=f'{bus.bus_number} has ended the {trip.get_direction_display().lower()} on {trip.route.route_name}.',
        notification_type='GENERAL',
        priority='LOW',
        include_driver=False,
    )
    return trip


def advance_simulation(bus, step=0.45):
    trip = active_trip(bus)
    if not trip:
        raise ValueError('Start a trip before simulating movement.')
    stops, coordinates = stop_rows(trip.route)
    if trip.direction == 'FROM_COLLEGE':
        trip.route_progress = max(0.0, trip.route_progress - step)
    else:
        trip.route_progress = min(float(len(stops) - 1), trip.route_progress + step)
    trip.save(update_fields=['route_progress'])
    latitude, longitude = point_at_progress(coordinates, trip.route_progress)
    record_ping(bus, latitude, longitude, speed_kmh=32, source='SIMULATION', trip=trip)
    return trip


def report_delay(bus, minutes, reason):
    trip = active_trip(bus)
    if not trip:
        raise ValueError('Start a trip before reporting a delay.')
    minutes = max(1, int(minutes))
    trip.delay_minutes = minutes
    trip.delay_reason = (reason or '').strip()
    trip.status = 'DELAYED'
    trip.save(update_fields=['delay_minutes', 'delay_reason', 'status'])
    detail = trip.delay_reason or 'The driver reported a delay.'
    notify_bus_audience(
        bus,
        title=f'{bus.bus_number} is delayed by {minutes} min',
        message=(
            f'{bus.bus_number} on {trip.route.route_name} is running about {minutes} minutes late. {detail}'
        ),
        notification_type='BUS_DELAY',
        priority='HIGH',
        include_driver=False,
        metadata={'bus_id': bus.id, 'delay_minutes': minutes},
    )
    return trip


def notify_bus_audience(bus, title, message, notification_type='GENERAL', priority='NORMAL', include_driver=True, metadata=None):
    recipients = {}
    assignments = StudentBusAssignment.objects.filter(bus=bus, status='ACTIVE').select_related('student__user')
    for assignment in assignments:
        recipients[assignment.student.user_id] = assignment.student.user
        for parent in assignment.student.parents.select_related('user'):
            recipients[parent.user_id] = parent.user
    if include_driver:
        driver = bus.get_active_driver()
        if driver:
            recipients[driver.user_id] = driver.user
    for user in recipients.values():
        send_notification(
            recipient=user,
            title=title,
            message=message,
            notification_type=notification_type,
            priority=priority,
            metadata=metadata or {'bus_id': bus.id},
        )
    return len(recipients)


def announce(bus, title, message, notification_type):
    if notification_type not in ('BUS_DELAY', 'ROUTE_CHANGE', 'GENERAL'):
        notification_type = 'GENERAL'
    priority = 'HIGH' if notification_type in ('BUS_DELAY', 'ROUTE_CHANGE') else 'NORMAL'
    count = notify_bus_audience(
        bus,
        title=title,
        message=message,
        notification_type=notification_type,
        priority=priority,
        include_driver=True,
    )
    return count


def check_approach_notifications(trip, stops, coordinates, speed_kmh):
    if not stops or trip.status not in ACTIVE_STATUSES:
        return
    notified = list(trip.approach_notified or [])
    changed = False
    assignments = StudentBusAssignment.objects.filter(
        bus=trip.bus, route=trip.route, status='ACTIVE'
    ).select_related('student__user', 'active_pickup_stop', 'active_drop_stop')
    for assignment in assignments:
        target = assignment.active_pickup_stop if trip.direction == 'TO_COLLEGE' else assignment.active_drop_stop
        if target.route_id != trip.route_id:
            continue
        target_index = target.stop_sequence - 1
        if has_passed_stop(trip.route_progress, target_index, trip.direction):
            continue
        distance = remaining_km(coordinates, trip.route_progress, target_index, trip.direction)
        if distance > APPROACH_KM:
            continue
        key = f'{assignment.student_id}:{target.id}:{trip.direction}'
        if key in notified:
            continue
        notified.append(key)
        changed = True
        kind = 'pickup' if trip.direction == 'TO_COLLEGE' else 'drop'
        minutes = eta_minutes(distance, speed_kmh, 0)
        when = 'now' if minutes <= 1 else f'in about {minutes} min'
        title = f'{trip.bus.bus_number} is approaching {target.stop_name}'
        message = (
            f'{trip.bus.bus_number} is near the {kind} stop {target.stop_name} ({when}). '
            f'Please be ready at the stop.'
        )
        send_notification(
            recipient=assignment.student.user,
            title=title,
            message=message,
            notification_type='GEOFENCE_APPROACH',
            priority='HIGH',
            metadata={'bus_id': trip.bus_id, 'stop_id': target.id},
        )
        for parent in assignment.student.parents.select_related('user'):
            send_notification(
                recipient=parent.user,
                title=title,
                message=f'Update for {assignment.student.user.get_full_name()}: {message}',
                notification_type='GEOFENCE_APPROACH',
                priority='HIGH',
                metadata={'bus_id': trip.bus_id, 'stop_id': target.id, 'student_id': assignment.student_id},
            )
    if changed:
        trip.approach_notified = notified
        trip.save(update_fields=['approach_notified'])


def _combine(now, clock_time):
    local = timezone.localtime(now)
    combined = local.replace(
        hour=clock_time.hour, minute=clock_time.minute, second=0, microsecond=0
    )
    return combined


def student_live_status(assignment):
    """Status card for one student's assigned bus."""
    bus = assignment.bus
    trip = active_trip(bus)
    completed_today = False
    if trip is None:
        latest = BusTrip.objects.filter(bus=bus).select_related('route').order_by('-started_at').first()
        if latest and latest.status == 'COMPLETED' and timezone.localdate(latest.started_at) == timezone.localdate():
            trip = latest
            completed_today = True
    ping = latest_ping(bus)
    route = trip.route if trip else assignment.route
    stops, coordinates = stop_rows(route) if route else ([], [])
    direction = trip.direction if trip and trip.status in ACTIVE_STATUSES else 'TO_COLLEGE'
    progress = trip.route_progress if trip else 0.0
    if ping and trip and trip.status in ACTIVE_STATUSES and ping.trip_id == trip.id:
        progress = project_progress(float(ping.latitude), float(ping.longitude), coordinates) if coordinates else progress

    target = assignment.active_pickup_stop if direction == 'TO_COLLEGE' else assignment.active_drop_stop
    target_index = max(0, target.stop_sequence - 1) if target else 0
    scheduled = target.scheduled_pickup_time if direction == 'TO_COLLEGE' else target.scheduled_drop_time
    now = timezone.now()
    speed = float(ping.speed_kmh) if ping else 0
    delay = trip.delay_minutes if trip and trip.status in ACTIVE_STATUSES else 0

    if not trip or trip.status == 'COMPLETED':
        phase = 'COMPLETED' if completed_today else 'NOT_DEPARTED'
        phase_label = 'Trip completed' if completed_today else 'Has not departed'
        eta = None
        passed = False
        distance = None
    else:
        passed = has_passed_stop(progress, target_index, direction)
        distance = remaining_km(coordinates, progress, target_index, direction)
        eta = None if passed else eta_minutes(distance, speed, delay)
        if passed:
            phase, phase_label = 'PASSED_STOP', 'Already passed your stop'
        elif distance is not None and distance <= 0.15:
            phase, phase_label = 'ARRIVING', 'Arriving at your stop'
        else:
            eta_clock = timezone.localtime(now) + timedelta(minutes=eta or 0)
            late = delay > 0 or (
                scheduled and eta_clock > _combine(now, scheduled) + timedelta(minutes=5)
            )
            if late:
                label = f'Delayed by {delay} min' if delay else 'Running late'
                phase, phase_label = 'DELAYED', label
            else:
                phase, phase_label = 'ON_THE_WAY', 'On the way'

    eta_clock = None
    if eta is not None:
        eta_clock = (timezone.localtime(now) + timedelta(minutes=eta)).strftime('%H:%M')

    fresh = bool(ping and (now - ping.recorded_at).total_seconds() <= FRESH_SECONDS)
    latitude = float(ping.latitude) if ping else None
    longitude = float(ping.longitude) if ping else None
    if latitude is None and coordinates:
        latitude, longitude = point_at_progress(coordinates, progress)

    between = _between_label(stops, progress)
    return {
        'bus_id': bus.id,
        'bus_number': bus.bus_number,
        'registration_number': bus.registration_number,
        'route_name': route.route_name if route else '',
        'route_code': route.route_code if route else '',
        'direction': trip.direction if trip else None,
        'direction_label': trip.get_direction_display() if trip else 'No active trip',
        'trip_active': bool(trip and trip.status in ACTIVE_STATUSES),
        'phase': phase,
        'phase_label': phase_label,
        'latitude': latitude,
        'longitude': longitude,
        'speed_kmh': speed,
        'recorded_at': ping.recorded_at.isoformat() if ping else None,
        'location_fresh': fresh,
        'location_source': ping.source if ping else None,
        'target_stop_name': target.stop_name if target else '',
        'target_kind': 'pickup' if direction == 'TO_COLLEGE' else 'drop',
        'scheduled_time': scheduled.strftime('%H:%M') if scheduled else '',
        'eta_minutes': eta,
        'eta_clock': eta_clock,
        'delay_minutes': delay,
        'delay_reason': trip.delay_reason if trip else '',
        'passed_stop': phase == 'PASSED_STOP',
        'between': between,
        'stops': [
            {
                'id': stop.id,
                'name': stop.stop_name,
                'sequence': stop.stop_sequence,
                'lat': float(stop.latitude),
                'lng': float(stop.longitude),
            }
            for stop in stops
        ],
    }


def fleet_bus_status(bus):
    trip = active_trip(bus)
    ping = latest_ping(bus)
    route = trip.route if trip else route_for_bus(bus)
    stops, coordinates = stop_rows(route) if route else ([], [])
    progress = trip.route_progress if trip else 0.0
    now = timezone.now()
    fresh = bool(ping and (now - ping.recorded_at).total_seconds() <= FRESH_SECONDS)
    latitude = float(ping.latitude) if ping else None
    longitude = float(ping.longitude) if ping else None
    if trip and trip.status in ACTIVE_STATUSES:
        phase = 'DELAYED' if trip.status == 'DELAYED' else 'EN_ROUTE'
        phase_label = f'Delayed by {trip.delay_minutes} min' if trip.status == 'DELAYED' else 'En route'
    elif trip is None:
        latest = BusTrip.objects.filter(bus=bus).order_by('-started_at').first()
        if latest and latest.status == 'COMPLETED' and timezone.localdate(latest.started_at) == timezone.localdate():
            phase, phase_label = 'COMPLETED', 'Trip completed'
            route = latest.route
        else:
            phase, phase_label = 'NOT_DEPARTED', 'Has not departed'
    else:
        phase, phase_label = 'NOT_DEPARTED', 'Has not departed'

    next_name = ''
    if stops and trip and trip.status in ACTIVE_STATUSES:
        index = upcoming_stop_index(progress, trip.direction, len(stops))
        next_name = stops[index].stop_name
    return {
        'bus_id': bus.id,
        'bus_number': bus.bus_number,
        'registration_number': bus.registration_number,
        'route_name': route.route_name if route else 'Unassigned',
        'route_code': route.route_code if route else '',
        'driver_name': _driver_name(bus),
        'passenger_count': bus.current_occupancy_count(),
        'direction_label': trip.get_direction_display() if trip and trip.status in ACTIVE_STATUSES else 'No active trip',
        'phase': phase,
        'phase_label': phase_label,
        'delay_minutes': trip.delay_minutes if trip and trip.status in ACTIVE_STATUSES else 0,
        'delay_reason': trip.delay_reason if trip and trip.status in ACTIVE_STATUSES else '',
        'latitude': latitude,
        'longitude': longitude,
        'speed_kmh': float(ping.speed_kmh) if ping else 0,
        'location_fresh': fresh,
        'recorded_at': ping.recorded_at.isoformat() if ping else None,
        'between': _between_label(stops, progress) if trip and trip.status in ACTIVE_STATUSES else '',
        'next_stop': next_name,
        'stops': [
            {'name': stop.stop_name, 'lat': float(stop.latitude), 'lng': float(stop.longitude), 'sequence': stop.stop_sequence}
            for stop in stops
        ],
    }


def _driver_name(bus):
    driver = bus.get_active_driver()
    if not driver:
        return 'Unassigned'
    return driver.user.get_full_name() or driver.user.username


def _between_label(stops, progress):
    if len(stops) < 2:
        return ''
    index = max(0, min(int(progress), len(stops) - 2))
    if abs(progress - round(progress)) < 0.05:
        at = max(0, min(int(round(progress)), len(stops) - 1))
        return f'At {stops[at].stop_name}'
    return f'Between {stops[index].stop_name} and {stops[index + 1].stop_name}'


def user_can_view_bus(user, bus):
    if user.is_admin_role():
        return True
    if hasattr(user, 'driver_profile'):
        return user.driver_profile.bus_assignments.filter(bus=bus, is_active=True).exists()
    if hasattr(user, 'student_profile'):
        return StudentBusAssignment.objects.filter(
            student=user.student_profile, bus=bus, status='ACTIVE'
        ).exists()
    if hasattr(user, 'parent_profile'):
        child_ids = user.parent_profile.students.values_list('id', flat=True)
        return StudentBusAssignment.objects.filter(
            student_id__in=child_ids, bus=bus, status='ACTIVE'
        ).exists()
    return False
