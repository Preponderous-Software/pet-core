"""Direct commands: tap/hold on a pet, send to a spot, which pet is looked at (SPEC section 7)."""

import math
from dataclasses import dataclass

from .model import PetMode, Vec3, distance, flat_distance


@dataclass
class PressRules:
    hold_seconds: float = 0.5
    fill_delay: float = 0.12
    look_away_seconds: float = 0.25


class HoldPress:
    def __init__(self, rules=None):
        self._r = rules or PressRules()
        self.id = None
        self._since = self._last = self._away = 0.0
        self._used = False

    @property
    def active(self):
        return self.id is not None

    def start(self, pet_id, now):
        self.id = pet_id
        self._since = self._last = now
        self._away = 0.0
        self._used = False

    def cancel(self):
        self.id = None

    def tick(self, now, key_down, on_pet):
        """Returns none, pending, tap or hold."""
        if self.id is None:
            return "none"
        dt = max(0.0, now - self._last)
        self._last = now
        if self._used:
            if not key_down:
                self.id = None
            return "none"
        self._away = 0.0 if on_pet else self._away + dt
        if self._away > self._r.look_away_seconds:
            self._used = True
            if not key_down:
                self.id = None
            return "none"
        held = now - self._since
        if not key_down:
            self.id = None
            return "tap" if held < self._r.hold_seconds else "none"
        if held >= self._r.hold_seconds:
            self._used = True
            return "hold"
        return "pending"

    def fill(self, now):
        if self.id is None or self._used:
            return 0.0
        t = (now - self._since - self._r.fill_delay) / (self._r.hold_seconds - self._r.fill_delay)
        return 0.0 if t <= 0 else 1.0 if t >= 1 else t


@dataclass
class SendRules:
    range: float = 30.0
    ground_normal_y: float = 0.6
    nav_slack: float = 1.2
    nav_slack_y: float = 1.5
    look_radius: float = 0.6
    look_widen: float = 0.01
    look_tie: float = 0.15
    spread_radius: float = 0.9


def validate_send(eye, hit, hit_point, normal_y, sampled, nav_point, r=None):
    """Returns (result, target): result is ok, no_spot, too_far, not_ground or no_path."""
    r = r or SendRules()
    if not hit or any(math.isnan(v) for v in (hit_point.x, hit_point.y, hit_point.z)):
        return "no_spot", hit_point
    if distance(eye, hit_point) > r.range:
        return "too_far", hit_point
    if not (normal_y >= r.ground_normal_y):
        return "not_ground", hit_point
    if not sampled or flat_distance(hit_point, nav_point) > r.nav_slack or abs(hit_point.y - nav_point.y) > r.nav_slack_y:
        return "no_path", hit_point
    return "ok", nav_point


def pick_send(candidates, send_all):
    """candidates: (id, mode, distance) tuples. Following pets only, nearest first, stable."""
    following = [c for c in candidates if c[1] == PetMode.FOLLOW and c[0] and not math.isnan(c[2])]
    following = sorted(following, key=lambda c: c[2])
    ids = [c[0] for c in following]
    return ids if send_all else ids[:1]


def spread(spot, index, count, r=None):
    r = r or SendRules()
    if count <= 1 or index < 0:
        return spot
    a = math.pi * 2.0 * index / count
    return spot + Vec3(math.cos(a) * r.spread_radius, 0.0, math.sin(a) * r.spread_radius)


def looked_at(eye, forward, points, r=None):
    r = r or SendRules()
    fl = forward.length
    if fl < 1e-5:
        return -1
    f = forward.scale(1.0 / fl)
    best, best_off, best_along = -1, float("inf"), float("inf")
    for i, pt in enumerate(points):
        to = pt - eye
        along = to.x * f.x + to.y * f.y + to.z * f.z
        if along <= 0 or along > r.range:
            continue
        off = (to - f.scale(along)).length
        if off > r.look_radius + along * r.look_widen:
            continue
        if off < best_off - r.look_tie or (abs(off - best_off) <= r.look_tie and along < best_along):
            best, best_off, best_along = i, off, along
    return best
