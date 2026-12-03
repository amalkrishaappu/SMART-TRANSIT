"""Distance and route-progress helpers for live bus tracking.

Progress is a float along an ordered list of stops. 0 is the first stop,
1 is the second stop, and so on. A value of 2.4 sits 40% of the way from
stop index 2 toward stop index 3.
"""
import math

NOMINAL_SPEED_KMH = 28.0
PASSED_EPSILON = 0.08


def haversine_km(lat1, lon1, lat2, lon2):
    radius = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


def clamp_progress(progress, stop_count):
    if stop_count <= 1:
        return 0.0
    return max(0.0, min(float(progress), stop_count - 1))


def point_at_progress(stops, progress):
    """Return (lat, lng) for a fractional progress along stop coordinates."""
    if not stops:
        return None
    progress = clamp_progress(progress, len(stops))
    index = int(progress)
    if index >= len(stops) - 1:
        return float(stops[-1][0]), float(stops[-1][1])
    fraction = progress - index
    lat = float(stops[index][0]) + (float(stops[index + 1][0]) - float(stops[index][0])) * fraction
    lng = float(stops[index][1]) + (float(stops[index + 1][1]) - float(stops[index][1])) * fraction
    return lat, lng


def project_progress(lat, lng, stops):
    """Snap a GPS reading onto the nearest point of the route polyline."""
    if not stops:
        return 0.0
    if len(stops) == 1:
        return 0.0
    best_distance = None
    best_progress = 0.0
    for index in range(len(stops) - 1):
        start_lat, start_lng = float(stops[index][0]), float(stops[index][1])
        end_lat, end_lng = float(stops[index + 1][0]), float(stops[index + 1][1])
        delta_lat = end_lat - start_lat
        delta_lng = end_lng - start_lng
        denom = delta_lat * delta_lat + delta_lng * delta_lng
        if denom == 0:
            fraction = 0.0
        else:
            fraction = ((lat - start_lat) * delta_lat + (lng - start_lng) * delta_lng) / denom
            fraction = max(0.0, min(1.0, fraction))
        projected_lat = start_lat + delta_lat * fraction
        projected_lng = start_lng + delta_lng * fraction
        distance = haversine_km(lat, lng, projected_lat, projected_lng)
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_progress = index + fraction
    return best_progress


def path_km(stops, start_progress, end_progress):
    """Kilometres along the polyline between two progress values."""
    if len(stops) < 2:
        return 0.0
    maximum = len(stops) - 1
    start_progress = max(0.0, min(float(start_progress), maximum))
    end_progress = max(0.0, min(float(end_progress), maximum))
    cursor = start_progress
    target = end_progress
    total = 0.0
    # Walk segment by segment so a fractional start and end are both included.
    guard = 0
    while abs(target - cursor) > 1e-9 and guard < len(stops) + 2:
        guard += 1
        if target > cursor:
            nxt = min(target, math.floor(cursor) + 1.0)
            if nxt <= cursor:
                nxt = target
        else:
            nxt = max(target, math.ceil(cursor) - 1.0)
            if nxt >= cursor:
                nxt = target
        start_point = point_at_progress(stops, cursor)
        end_point = point_at_progress(stops, nxt)
        total += haversine_km(start_point[0], start_point[1], end_point[0], end_point[1])
        cursor = nxt
    return total


def has_passed_stop(progress, target_index, direction):
    if direction == 'FROM_COLLEGE':
        return progress < target_index - PASSED_EPSILON
    return progress > target_index + PASSED_EPSILON


def remaining_km(stops, progress, target_index, direction):
    if has_passed_stop(progress, target_index, direction):
        return 0.0
    return path_km(stops, progress, target_index)


def eta_minutes(remaining_distance_km, speed_kmh, extra_delay_minutes=0):
    speed = speed_kmh if speed_kmh and speed_kmh >= 8 else NOMINAL_SPEED_KMH
    moving = (remaining_distance_km / speed) * 60 if remaining_distance_km else 0
    return max(0, int(round(moving)) + int(extra_delay_minutes or 0))


def upcoming_stop_index(progress, direction, stop_count):
    if stop_count <= 0:
        return 0
    if direction == 'FROM_COLLEGE':
        return max(0, min(stop_count - 1, math.floor(progress - 1e-6)))
    return max(0, min(stop_count - 1, math.ceil(progress - 1e-6)))
