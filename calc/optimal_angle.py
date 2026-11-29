# pyright: standard

""" The module responsible for calculating the initial pitch and yaw to achieve an elliptical orbit with the specified
apoapsis (see the "Optimal Angle" section of report.typ).

The apoapsis after the first atmospheric pass is calculated from the orbital elements at atmospheric exit, using
conservation of energy and angular momentum, and the free angle is found with the secant method. Only the
atmospheric pass is integrated (compiled with Numba, see ``calc/trajectory.py``); the secant method is plain Python.
All quantities are in SI units (m, m/s, s, rad). """

import math

import numpy as np
from numba import njit
from pyglm import glm
from typing import Literal

from calc.constants import (
    GRAVITATIONAL_CONSTANT, SPACECRAFT_DRAG_COEFFICIENT, SPACECRAFT_LIFT_COEFFICIENT, TITAN_MASS_KG, TITAN_RADIUS_M,
)
from calc.trajectory import ATMOSPHERE_RADIUS_M, initial_velocity, is_inside_titan, length, runge_kutta

GUESSES_NOT_CAPTURED = (
    "The first guess, and a second guess near it, must give a captured orbit (no miss, crash or escape)."
)


@njit(cache=True)
def radius_from_state(position, velocity) -> float:
    """ Calculates the apoapsis distance (from Titan's centre) of the orbit through ``position`` with ``velocity``,
        when only gravity acts. Returns NaN if the orbit isn't closed (it escapes). """

    gm = GRAVITATIONAL_CONSTANT * TITAN_MASS_KG

    # The specific (per unit mass) energy and angular momentum, which are both conserved after exit.
    energy = 0.5 * (velocity[0] * velocity[0] + velocity[1] * velocity[1] + velocity[2] * velocity[2]) - gm / length(position)
    angular_momentum = length(np.array([position[1] * velocity[2] - position[2] * velocity[1],
                                        position[2] * velocity[0] - position[0] * velocity[2],
                                        position[0] * velocity[1] - position[1] * velocity[0]]))

    if energy >= 0:
        return math.nan

    # energy * r_a^2 + GM * r_a - h^2 / 2 = 0. As the energy is negative, the larger root takes the minus sign.
    discriminant = max(gm * gm + 2 * energy * angular_momentum * angular_momentum, 0.0)
    return (-gm - math.sqrt(discriminant)) / (2 * energy)


@njit(cache=True)
def apoapsis_radius_after_pass(initial_position, initial_velocity, time_step, max_time, drag_coefficient,
                               lift_coefficient) -> float:
    """ Simulates the first atmospheric pass and returns the apoapsis distance of the orbit just after the
        spacecraft leaves the atmosphere. Returns NaN if it misses the atmosphere, crashes into the surface, escapes
        or is still inside after ``max_time``. """

    position, velocity, time = initial_position.copy(), initial_velocity.copy(), 0.0
    atmosphere_radius_squared = ATMOSPHERE_RADIUS_M * ATMOSPHERE_RADIUS_M
    has_entered = False

    while True:
        if is_inside_titan(position) or time > max_time:
            return math.nan  # Crashed, or never came out.

        distance_squared = position[0] * position[0] + position[1] * position[1] + position[2] * position[2]
        if distance_squared < atmosphere_radius_squared:
            has_entered = True
        elif has_entered:
            return radius_from_state(position, velocity)
        elif position[0] * velocity[0] + position[1] * velocity[1] + position[2] * velocity[2] > 0:
            # Moving away from Titan without having entered: the closest approach missed the atmosphere.
            return math.nan

        position, velocity, time = runge_kutta(position, velocity, time, time_step, drag_coefficient, lift_coefficient)


def apoapsis_radius(initial_pos, speed: float, pitch: float, yaw: float, time_step: float = 1.0,
                    max_time: float = 86_400.0, drag_coefficient: float = SPACECRAFT_DRAG_COEFFICIENT,
                    lift_coefficient: float = SPACECRAFT_LIFT_COEFFICIENT) -> float | None:
    """ The apoapsis distance (from Titan's centre, in m) after the first atmospheric pass, or ``None`` if it misses
        the atmosphere, crashes or escapes. """
    radius = apoapsis_radius_after_pass(np.array(tuple(initial_pos), dtype=np.float64),
                                        initial_velocity(speed, pitch, yaw), float(time_step), float(max_time),
                                        float(drag_coefficient), float(lift_coefficient))
    return None if math.isnan(radius) else float(radius)


class Apoapsis:
    """ Finds the initial pitch or yaw (with the other held constant) for which the orbit after the first
        atmospheric pass has the desired apoapsis, with the secant method. """

    _MAX_STEP_HALVINGS = 20
    """ How many times a secant step is halved back towards the last good guess when it lands on a trajectory
        with no apoapsis (it misses the atmosphere, crashes or escapes). """

    def __init__(self, desired_altitude_m: float, initial_pos, speed: float, pitch: float | None = None,
                 yaw: float | None = None, time_step: float = 1.0, max_time: float = 86_400.0,
                 drag_coefficient: float = SPACECRAFT_DRAG_COEFFICIENT,
                 lift_coefficient: float = SPACECRAFT_LIFT_COEFFICIENT) -> None:
        """ Exactly one of ``pitch`` and ``yaw`` is given: that angle is held constant and the other is free. """

        if (pitch is None) == (yaw is None):
            raise ValueError("Give exactly one of the pitch and yaw, as the other is solved for.")

        self.fixed_angle = pitch if pitch is not None else yaw
        """ The value of the angle that is held constant. """
        self.free_angle: Literal["pitch", "yaw"] = "pitch" if pitch is None else "yaw"
        """ Which angle is solved for. Every ``angle`` argument below is a value of this angle. """

        self.desired_radius_m = TITAN_RADIUS_M + desired_altitude_m
        """ The desired apoapsis distance from Titan's centre, R + H (this is what the apoapsis is compared to). """

        self.initial_pos = initial_pos
        self.speed = speed
        self.time_step = time_step
        self.max_time = max_time
        """ The longest a single atmospheric pass is simulated for, as a safety net. """
        self.drag_coefficient = drag_coefficient
        self.lift_coefficient = lift_coefficient

    def angles(self, angle: float) -> tuple[float, float]:
        """ The initial (pitch, yaw) for a value of the free ``angle``. """
        assert self.fixed_angle is not None
        return (angle, self.fixed_angle) if self.free_angle == "pitch" else (self.fixed_angle, angle)

    def f(self, angle: float) -> float | None:
        """ The difference between the desired and achieved apoapses for an initial free ``angle``, whose root the
            secant method finds. Returns ``None`` if there is no apoapsis. """

        radius = apoapsis_radius(self.initial_pos, self.speed, *self.angles(angle), self.time_step, self.max_time,
                                 self.drag_coefficient, self.lift_coefficient)
        return None if radius is None else self.desired_radius_m - radius

    def solve(self, angle_0: float, angle_1: float, tolerance_m: float = 1.0, max_iterations: int = 50) -> float:
        """ Finds the free angle giving the desired apoapsis with the secant method, starting from the two guesses
            ``angle_0`` and ``angle_1``. The first guess must give a captured orbit, and the second is moved
            towards the first until it does too. Stops once the apoapsis is within ``tolerance_m`` of the desired
            one. """

        f_0 = self.f(angle_0)
        if f_0 is None:
            raise ValueError(GUESSES_NOT_CAPTURED)

        # The range of captured orbits can be narrower than the gap between the guesses, so the second guess is
        # pulled back towards the first until it's captured too, like a step that leaves the range below.
        f_1 = self.f(angle_1)
        halvings = 0
        while f_1 is None:
            halvings += 1
            if halvings > Apoapsis._MAX_STEP_HALVINGS:
                raise ValueError(GUESSES_NOT_CAPTURED)
            angle_1 = 0.5 * (angle_0 + angle_1)
            f_1 = self.f(angle_1)

        for _ in range(max_iterations):
            if abs(f_1) < tolerance_m:
                return angle_1
            if f_1 == f_0:
                raise ArithmeticError("The secant is flat, so the method can't continue. Try other guesses.")

            angle_2 = angle_1 - f_1 * (angle_1 - angle_0) / (f_1 - f_0)
            f_2 = self.f(angle_2)

            # f has no value where the spacecraft misses, crashes or escapes, so step back towards the last guess.
            halvings = 0
            while f_2 is None:
                halvings += 1
                if halvings > Apoapsis._MAX_STEP_HALVINGS:
                    raise ArithmeticError("The secant method left the range of captured orbits.")
                angle_2 = 0.5 * (angle_1 + angle_2)
                f_2 = self.f(angle_2)

            angle_0, f_0, angle_1, f_1 = angle_1, f_1, angle_2, f_2

        raise ArithmeticError(f"The secant method didn't converge within {max_iterations} iterations.")


def calculate_optimal_angle(desired_altitude_m: float, initial_pos, speed: float, guesses: tuple[float, float],
                            pitch: float | None = None, yaw: float | None = None,
                            drag_coefficient: float = SPACECRAFT_DRAG_COEFFICIENT,
                            lift_coefficient: float = SPACECRAFT_LIFT_COEFFICIENT) -> glm.dvec2:
    """ Finds the initial (pitch, yaw) giving an apoapsis ``desired_altitude_m`` above Titan's surface after the
        first atmospheric pass. Exactly one of ``pitch`` and ``yaw`` is given and held constant, and the other is
        solved for with the secant method, starting from the two ``guesses`` (in rad) for it. """

    angle = Apoapsis(desired_altitude_m, initial_pos, speed, pitch=pitch, yaw=yaw, drag_coefficient=drag_coefficient,
                     lift_coefficient=lift_coefficient).solve(*guesses)
    return glm.dvec2(angle, yaw) if pitch is None else glm.dvec2(pitch, angle)


# Test code (run using "py -m calc.optimal_angle"). Both should find a pitch of 4.884167 deg and a yaw of 10.833173 deg.
if __name__ == "__main__":

    import time

    initial_pos = (-12_000_000.0, 2_000_000.0, 0.0)

    for name, kwargs, guesses in (("pitch", {"yaw": 0.0}, (4.875, 4.8875)), ("yaw", {"pitch": 0.0}, (10.825, 10.83))):
        guesses = (np.radians(guesses[0]), np.radians(guesses[1]))

        start = time.perf_counter()
        angles = calculate_optimal_angle(9_000_000, initial_pos, 6_500, guesses, **kwargs)
        elapsed = time.perf_counter() - start

        radius = apoapsis_radius(initial_pos, 6_500, angles.x, angles.y)
        print(f"Solving for the {name}: pitch = {np.degrees(angles.x):.6f} deg, yaw = {np.degrees(angles.y):.6f} deg, "
              f"apoapsis altitude = {(radius or 0.0) - TITAN_RADIUS_M:,.1f} m ({elapsed * 1000:.1f} ms, including "
              f"compiling on the first run)")
