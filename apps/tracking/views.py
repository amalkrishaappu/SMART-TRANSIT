import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.fleet.models import Bus, StudentBusAssignment

from .models import BusTrip
from .services import (
    active_trip,
    advance_simulation,
    announce,
    end_trip,
    fleet_bus_status,
    record_ping,
    report_delay,
    start_trip,
    student_live_status,
    user_can_view_bus,
)


def _driver_bus(user):
    if not hasattr(user, 'driver_profile'):
        return None
    assignment = user.driver_profile.bus_assignments.select_related('bus').filter(is_active=True).first()
    return assignment.bus if assignment else None


def _json_error(exc, status=400):
    return JsonResponse({'detail': str(exc)}, status=status)


@login_required
@require_GET
def my_bus_status(request):
    if not hasattr(request.user, 'student_profile'):
        return JsonResponse({'detail': 'Only students can open their own bus tracker.'}, status=403)
    assignment = (
        StudentBusAssignment.objects.select_related(
            'bus', 'route', 'active_pickup_stop', 'active_drop_stop'
        )
        .filter(student=request.user.student_profile, status='ACTIVE')
        .first()
    )
    if not assignment:
        return JsonResponse({'detail': 'No bus has been allotted yet.'}, status=404)
    return JsonResponse(student_live_status(assignment))


@login_required
@require_GET
def bus_status(request, bus_id):
    bus = get_object_or_404(Bus, id=bus_id)
    if not user_can_view_bus(request.user, bus):
        return JsonResponse({'detail': 'You cannot view this bus.'}, status=403)
    if hasattr(request.user, 'student_profile'):
        assignment = StudentBusAssignment.objects.select_related(
            'bus', 'route', 'active_pickup_stop', 'active_drop_stop'
        ).filter(student=request.user.student_profile, bus=bus, status='ACTIVE').first()
        if assignment:
            return JsonResponse(student_live_status(assignment))
    if hasattr(request.user, 'parent_profile'):
        child_ids = request.user.parent_profile.students.values_list('id', flat=True)
        assignment = StudentBusAssignment.objects.select_related(
            'bus', 'route', 'active_pickup_stop', 'active_drop_stop', 'student__user'
        ).filter(student_id__in=child_ids, bus=bus, status='ACTIVE').first()
        if assignment:
            payload = student_live_status(assignment)
            payload['student_name'] = assignment.student.user.get_full_name()
            return JsonResponse(payload)
    return JsonResponse(fleet_bus_status(bus))


@login_required
@require_GET
def fleet_status(request):
    if not request.user.is_admin_role():
        return JsonResponse({'detail': 'Administrator privileges required.'}, status=403)
    buses = Bus.objects.all().order_by('bus_number')
    return JsonResponse({'buses': [fleet_bus_status(bus) for bus in buses]})


@login_required
@require_POST
def driver_ping(request):
    bus = _driver_bus(request.user)
    if not bus:
        return JsonResponse({'detail': 'No bus is assigned to this driver.'}, status=403)
    try:
        body = json.loads(request.body.decode() or '{}')
        latitude = float(body['latitude'])
        longitude = float(body['longitude'])
        speed = float(body.get('speed_kmh') or 0)
        heading = body.get('heading')
        heading = float(heading) if heading not in (None, '') else None
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Send latitude and longitude as numbers.'}, status=400)
    trip = active_trip(bus)
    record_ping(bus, latitude, longitude, speed_kmh=speed, heading=heading, source='GPS', trip=trip)
    return JsonResponse({'status': 'SUCCESS', 'bus_number': bus.bus_number})


@login_required
@require_POST
def driver_start_trip(request):
    bus = _driver_bus(request.user)
    if not bus:
        return JsonResponse({'detail': 'No bus is assigned to this driver.'}, status=403)
    try:
        body = json.loads(request.body.decode() or '{}')
    except json.JSONDecodeError:
        body = {}
    direction = body.get('direction', 'TO_COLLEGE')
    if direction not in ('TO_COLLEGE', 'FROM_COLLEGE'):
        return JsonResponse({'detail': 'Direction must be TO_COLLEGE or FROM_COLLEGE.'}, status=400)
    try:
        trip = start_trip(bus, request.user.driver_profile, direction)
    except ValueError as exc:
        return _json_error(exc)
    return JsonResponse({
        'status': 'SUCCESS',
        'trip_id': trip.id,
        'direction': trip.direction,
        'message': f'{bus.bus_number} trip started on {trip.route.route_code}.',
    })


@login_required
@require_POST
def driver_end_trip(request):
    bus = _driver_bus(request.user)
    if not bus:
        return JsonResponse({'detail': 'No bus is assigned to this driver.'}, status=403)
    try:
        end_trip(bus)
    except ValueError as exc:
        return _json_error(exc)
    return JsonResponse({'status': 'SUCCESS', 'message': f'{bus.bus_number} trip ended.'})


@login_required
@require_POST
def driver_simulate(request):
    bus = _driver_bus(request.user)
    if not bus:
        return JsonResponse({'detail': 'No bus is assigned to this driver.'}, status=403)
    try:
        advance_simulation(bus)
    except ValueError as exc:
        return _json_error(exc)
    return JsonResponse(fleet_bus_status(bus))


@login_required
@require_POST
def driver_delay(request):
    bus = _driver_bus(request.user)
    if not bus:
        return JsonResponse({'detail': 'No bus is assigned to this driver.'}, status=403)
    try:
        body = json.loads(request.body.decode() or '{}')
        minutes = int(body.get('minutes') or 0)
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({'detail': 'Delay minutes must be a number.'}, status=400)
    if minutes <= 0:
        return JsonResponse({'detail': 'Enter how many minutes the bus is delayed.'}, status=400)
    try:
        report_delay(bus, minutes, body.get('reason', ''))
    except ValueError as exc:
        return _json_error(exc)
    return JsonResponse({'status': 'SUCCESS', 'message': f'Delay of {minutes} minutes sent to passengers and parents.'})


@login_required
def admin_live_fleet_view(request):
    if not request.user.is_admin_role():
        return redirect('dashboard-redirect')
    if request.method == 'POST':
        bus = get_object_or_404(Bus, id=request.POST.get('bus_id'))
        title = request.POST.get('title', '').strip()
        message = request.POST.get('message', '').strip()
        notice_type = request.POST.get('notification_type', 'ROUTE_CHANGE')
        if not title or not message:
            messages.error(request, 'A title and a message are required.')
        else:
            count = announce(bus, title, message, notice_type)
            messages.success(request, f'Notice sent to {count} student, parent, and driver accounts for {bus.bus_number}.')
        return redirect('admin-live-fleet')

    buses = Bus.objects.all().order_by('bus_number')
    return render(request, 'admin/live_fleet.html', {
        'buses': buses,
        'active_trips': BusTrip.objects.filter(status__in=('EN_ROUTE', 'DELAYED')).count(),
    })
