"""The follow controller (SPEC section 6)."""

import math
from dataclasses import dataclass

from .model import PetMode, PetRandom, Vec3, ZERO, distance, effective_mode, flat_distance


@dataclass
class FollowRules:
    teleport_distance: float = 45.0
    broken_path_seconds: float = 3.0
    catch_up_distance: float = 12.0
    rejoin_distance: float = 15.0
    start_slack: float = 1.2
    stop_slack: float = 0.2
    sit_after: float = 2.5
    lie_after: float = 14.0
    still_speed: float = 0.3
    run_gap: float = 6.0
    owner_run_speed: float = 3.2
    walk_speed: float = 1.8
    run_speed: float = 5.5
    max_speed: float = 9.0
    run_speed_factor: float = 1.15
    min_follow_distance: float = 0.5
    broken_path_follow_factor: float = 2.5
    wander_speed: float = 1.1
    wander_radius: float = 5.0
    roam_radius: float = 12.0
    home_teleport_distance: float = 30.0
    stay_return_distance: float = 1.5
    stay_teleport_distance: float = 40.0
    stay_run_distance: float = 5.0
    stay_lie_after: float = 20.0
    arrived: float = 0.8
    idle_min: float = 4.0
    idle_spread: float = 8.0
    nap_chance_day: float = 0.3
    nap_chance_night: float = 0.7
    nap_min: float = 30.0
    nap_spread: float = 40.0


@dataclass
class FollowInput:
    mode: PetMode = PetMode.FOLLOW
    pet: Vec3 = ZERO
    owner: Vec3 = ZERO
    owner_forward: Vec3 = ZERO
    owner_speed: float = 0.0
    owner_in_vehicle: bool = False
    has_home: bool = False
    home: Vec3 = ZERO
    has_stay: bool = False
    stay: Vec3 = ZERO
    follow_distance: float = 0.0
    home_when_away: bool = False
    path_broken: bool = False
    night: bool = False


@dataclass
class FollowDecision:
    act: str  # hold, move, teleport
    pose: str  # stand, sit, lie, walk, run
    target: Vec3
    speed: float
    reason: str


def _back(i):
    fwd = i.owner_forward.flat_normalized()
    return Vec3(0.0, 0.0, -1.0) if fwd.flat_length < 0.5 else fwd.scale(-1.0)


def behind_of(i, r=None):
    r = r or FollowRules()
    return i.owner + _back(i).scale(max(r.min_follow_distance, i.follow_distance) + 0.5)


class FollowController:
    def __init__(self, seed, rules=None):
        self._r = rules or FollowRules()
        self._rng = PetRandom(seed)
        self._clock = 0.0
        self._owner_still = 0.0
        self._path_broken_for = 0.0
        self._moving = False
        self._owner_was_driving = False
        self._away_at_home = False
        self._has_wander = False
        self._wander_target = ZERO
        self._idle_until = 0.0
        self._nap_until = 0.0
        self._held_for = 0.0
        self._roam_anchor = None

    @property
    def away_at_home(self):
        return self._away_at_home

    def recall(self):
        self._away_at_home = False
        self._owner_was_driving = False
        self._has_wander = False
        self._nap_until = 0.0

    def tick(self, i, dt):
        r = self._r
        if dt < 0 or math.isnan(dt):
            dt = 0.0
        self._clock += dt
        self._owner_still = self._owner_still + dt if i.owner_speed < r.still_speed else 0.0
        self._path_broken_for = self._path_broken_for + dt if i.path_broken else 0.0

        mode = effective_mode(i.mode, i.has_home)
        if mode != PetMode.WANDER:
            self._roam_anchor = None
        if mode != PetMode.FOLLOW:
            self._away_at_home = False
            self._owner_was_driving = False
            if mode == PetMode.HOME:
                return self._at_home(i)
            if mode == PetMode.WANDER:
                return self._roaming(i)
            return self._staying(i, dt)

        if i.owner_in_vehicle:
            self._owner_was_driving = True
            self._moving = False
            if i.home_when_away and i.has_home:
                self._away_at_home = True
            else:
                return self._hold("sit", i.pet, "owner_in_vehicle")
        elif self._owner_was_driving:
            self._owner_was_driving = False
            if not self._away_at_home and flat_distance(i.pet, i.owner) > r.catch_up_distance:
                return self._teleport(behind_of(i, r), "owner_left_vehicle")

        if self._away_at_home:
            if not i.owner_in_vehicle and flat_distance(i.owner, i.pet) < r.rejoin_distance:
                self._away_at_home = False
            else:
                return self._at_home(i)
        return self._following(i)

    def _following(self, i):
        r = self._r
        follow = max(r.min_follow_distance, i.follow_distance)
        flat = flat_distance(i.pet, i.owner)
        full = distance(i.pet, i.owner)
        if full > r.teleport_distance:
            return self._teleport(behind_of(i, r), "too_far")
        if self._path_broken_for > r.broken_path_seconds and flat > follow * r.broken_path_follow_factor:
            return self._teleport(behind_of(i, r), "no_path")
        if not self._moving and flat > follow + r.start_slack:
            self._moving = True
        if self._moving and flat <= follow + r.stop_slack:
            self._moving = False
        if self._moving:
            run = flat > follow + r.run_gap or i.owner_speed > r.owner_run_speed
            if run:
                speed = min(r.max_speed, max(r.run_speed, i.owner_speed * r.run_speed_factor))
            else:
                speed = max(r.walk_speed, min(i.owner_speed, r.owner_run_speed))
            side = (i.pet - i.owner).flat_normalized()
            if side.flat_length < 0.5:
                side = _back(i)
            return FollowDecision("move", "run" if run else "walk", i.owner + side.scale(follow), speed,
                                  "catching_up" if run else "following")
        if self._owner_still > r.lie_after:
            pose = "lie"
        elif self._owner_still > r.sit_after:
            pose = "sit"
        else:
            pose = "stand"
        return self._hold(pose, i.pet, "by_owner")

    def _staying(self, i, dt):
        r = self._r
        spot = i.stay if i.has_stay else i.pet
        d = flat_distance(i.pet, spot)
        if d > r.stay_teleport_distance or (self._path_broken_for > r.broken_path_seconds and d > r.stay_return_distance * 2):
            self._held_for = 0.0
            return self._teleport(spot, "stay_teleport")
        if d > r.stay_return_distance:
            self._held_for = 0.0
            run = d > r.stay_run_distance
            return FollowDecision("move", "run" if run else "walk", spot, r.run_speed if run else r.walk_speed,
                                  "stay_run" if run else "stay_walk")
        self._held_for += dt
        return self._hold("lie" if self._held_for > r.stay_lie_after else "sit", i.pet, "staying")

    def _at_home(self, i):
        r = self._r
        from_home = flat_distance(i.pet, i.home)
        if from_home > r.home_teleport_distance or (self._path_broken_for > r.broken_path_seconds and from_home > r.wander_radius * 2):
            self._has_wander = False
            self._nap_until = 0.0
            return self._teleport(i.home, "home_teleport")
        return self._potter(i, i.home, r.wander_radius)

    def _roaming(self, i):
        if self._roam_anchor is None:
            self._roam_anchor = i.pet
            self._has_wander = False
        return self._potter(i, self._roam_anchor, self._r.roam_radius)

    def _potter(self, i, centre, radius):
        r = self._r
        if self._clock < self._nap_until:
            return self._hold("lie", i.pet, "napping")
        if self._has_wander:
            if flat_distance(i.pet, self._wander_target) > r.arrived and self._path_broken_for < r.broken_path_seconds:
                return self._wander(self._wander_target)
            self._has_wander = False
            self._idle_until = self._clock + r.idle_min + self._rng.next_double() * r.idle_spread
            if self._rng.next_double() < (r.nap_chance_night if i.night else r.nap_chance_day):
                self._nap_until = self._clock + r.nap_min + self._rng.next_double() * r.nap_spread
        if self._clock < self._idle_until:
            return self._hold("sit", i.pet, "resting")
        a = self._rng.next_double() * math.pi * 2.0
        rr = 1.0 + self._rng.next_double() * (radius - 1.0)
        self._wander_target = centre + Vec3(math.cos(a) * rr, 0.0, math.sin(a) * rr)
        self._has_wander = True
        return self._wander(self._wander_target)

    def _wander(self, to):
        return FollowDecision("move", "walk", to, self._r.wander_speed, "wandering")

    @staticmethod
    def _hold(pose, at, why):
        return FollowDecision("hold", pose, at, 0.0, why)

    def _teleport(self, to, why):
        self._moving = False
        self._path_broken_for = 0.0
        return FollowDecision("teleport", "stand", to, 0.0, why)

