# pyright: standard

""" The module responsible for the burn at the apoapsis which turns the orbit after the atmospheric pass into a
circular one, and for the trajectory with that burn.

The trajectory is integrated through the first atmospheric pass and on until the spacecraft stops climbing, the
apoapsis is pinned down by bisecting the last step, and the burn is the change of velocity to the circular orbit's
there. The burn is impulsive (instantaneous). At the apoapsis the velocity is perpendicular to the position, and the
circular orbit's speed there is sqrt(GM / r), so the burn is the change from one to the other, in the direction of
travel. All quantities are in SI units (m, m/s, s, rad). """

import math

from dataclasses import dataclass

import numpy as np
from numba import njit
from numpy.typing import NDArray

from calc.constants import GRAVITATIONAL_CONSTANT, SPACECRAFT_MASS_KG, TITAN_MASS_KG
from calc.trajectory import (
    ATMOSPHERE_RADIUS_M, Trajectory, TrajectoryArrays, calculate_trajectory, is_inside_titan, length, runge_kutta,
)


@dataclass(frozen=True)
class ApoapsisBurn:
    """ The impulsive burn at the apoapsis which circularises the orbit. """

    position: NDArray[np.float64]
    """ Where the burn happens (the apoapsis), in m. """
    velocity: NDArray[np.float64]
    """ The velocity just before the burn, in m/s. """
    time: float
    """ When the burn happens, in s. """
    delta_v: NDArray[np.float64]
    """ The change of velocity, in m/s. The thrust is along it. """

    @property
    def velocity_after(self) -> NDArray[np.float64]:
        """ The velocity just after the burn (the circular orbit's), in m/s. """
        return self.velocity + self.delta_v


@njit(cache=True)
def apoapsis_state(initial_position, initial_velocity, time_step, max_time, drag_coefficient, lift_coefficient):
    """ The state (position, velocity, time) at the first apoapsis after the atmospheric pass, found by bisecting
        the length of the time step during which the spacecraft stops climbing, and whether there is one: there
        isn't if it misses the atmosphere, crashes, escapes or doesn't get there within ``max_time``. """

    gm = GRAVITATIONAL_CONSTANT * TITAN_MASS_KG
    atmosphere_radius_squared = ATMOSPHERE_RADIUS_M * ATMOSPHERE_RADIUS_M
    position, velocity, time = initial_position.copy(), initial_velocity.copy(), 0.0
    has_entered = has_exited = False

    while True:
        if is_inside_titan(position) or time > max_time:
            return False, position, velocity, time  # Crashed, or took too long.

        distance_squared = position[0] * position[0] + position[1] * position[1] + position[2] * position[2]
        radial = position[0] * velocity[0] + position[1] * velocity[1] + position[2] * velocity[2]  # > 0 climbing

        if distance_squared < atmosphere_radius_squared:
            has_entered = True
        elif has_entered and not has_exited:
            # Just out of the atmosphere: from here only gravity acts, so a positive energy means it escapes.
            has_exited = True
            speed_squared = velocity[0] * velocity[0] + velocity[1] * velocity[1] + velocity[2] * velocity[2]
            if 0.5 * speed_squared - gm / math.sqrt(distance_squared) >= 0:
                return False, position, velocity, time
        elif not has_entered and radial > 0:
            return False, position, velocity, time  # Moving away without having entered: it missed the atmosphere.

        next_position, next_velocity, next_time = runge_kutta(position, velocity, time, time_step, drag_coefficient,
                                                              lift_coefficient)
        next_radial = (next_position[0] * next_velocity[0] + next_position[1] * next_velocity[1]
                       + next_position[2] * next_velocity[2])

        if has_exited and radial > 0 and next_radial <= 0:
            # The apoapsis is during this step: bisect its length for where the radial velocity is 0.
            apo_position, apo_velocity, apo_time = next_position, next_velocity, next_time  # The latest past it.
            low, high = 0.0, time_step
            for _ in range(64):
                if high - low <= 0.0:
                    break
                middle = 0.5 * (low + high)
                trial_position, trial_velocity, trial_time = runge_kutta(position, velocity, time, middle,
                                                                         drag_coefficient, lift_coefficient)
                trial_radial = (trial_position[0] * trial_velocity[0] + trial_position[1] * trial_velocity[1]
                                + trial_position[2] * trial_velocity[2])
                if trial_radial > 0:
                    low = middle
                else:
                    high = middle
                    apo_position, apo_velocity, apo_time = trial_position, trial_velocity, trial_time
            return True, apo_position, apo_velocity, apo_time

        position, velocity, time = next_position, next_velocity, next_time


def delta_v(position: NDArray[np.float64], velocity: NDArray[np.float64]) -> NDArray[np.float64]:
    """ The change of ``velocity`` at ``position`` which makes the orbit circular: to sqrt(GM / r), along the
        velocity without its radial part (which is ~0 at the apoapsis). """

    gm = GRAVITATIONAL_CONSTANT * TITAN_MASS_KG
    r = length(position)
    radial_direction = (1.0 / r) * position
    tangential = velocity + (-(radial_direction[0] * velocity[0] + radial_direction[1] * velocity[1]
                               + radial_direction[2] * velocity[2])) * radial_direction
    circular_velocity = (math.sqrt(gm / r) / length(tangential)) * tangential
    return circular_velocity + (-1.0) * velocity


def calculate_circular_burn(trajectory: Trajectory, time_step: float, max_time: float) -> ApoapsisBurn | None:
    """ The impulsive burn which circularises the orbit at the first apoapsis after the atmospheric pass of a
        ``trajectory``, integrated every ``time_step`` (s) for at most ``max_time`` (s). ``None`` if there's no such
        apoapsis (it misses the atmosphere, crashes, escapes or takes too long). """

    found, position, velocity, time = apoapsis_state(trajectory.position, trajectory.velocity, float(time_step),
                                                     float(max_time), trajectory.drag_coefficient,
                                                     trajectory.lift_coefficient)
    if not found:
        return None
    return ApoapsisBurn(position, velocity, float(time), delta_v(position, velocity))


def impulse(burn: ApoapsisBurn) -> np.ndarray:
    """ The impulse (the thrust integrated over the burn) the engine must give, m * delta v, in N s. The thrust
        points along it, and for a burn lasting ``t`` seconds its average magnitude is ``|impulse| / t``. """
    return SPACECRAFT_MASS_KG * burn.delta_v


def calculate_trajectory_with_burn(trajectory: Trajectory, time_step: float, max_time: float,
                                   max_points: int = 2_000_000) -> tuple[TrajectoryArrays, ApoapsisBurn | None]:
    """ Like ``Trajectory.calculate_trajectory``, but with the circularising burn at the first apoapsis after the
        atmospheric pass: the states up to the apoapsis, the apoapsis itself, and the circular orbit from there.
        If there's no apoapsis, it's the trajectory without a burn, and the burn is ``None``. """

    burn = calculate_circular_burn(trajectory, time_step, max_time)
    if burn is None:
        return trajectory.calculate_trajectory(time_step, max_time, max_points), None

    # The burn is found with the same steps, so the states before it are exactly the ones without the burn.
    coefficients = (trajectory.drag_coefficient, trajectory.lift_coefficient)
    before = calculate_trajectory(trajectory.position, trajectory.velocity, time_step, burn.time, max_points,
                                  *coefficients)
    after = calculate_trajectory(burn.position, burn.velocity_after, time_step, max_time - burn.time,
                                 max(max_points - len(before), 0), *coefficients)

    # ``after`` starts at the apoapsis, with the velocity after the burn.
    states = TrajectoryArrays(
        np.concatenate((before.positions, after.positions)),
        np.concatenate((before.velocities, after.velocities)),
        np.concatenate((before.times, after.times + burn.time)),
        after.impacted,
        after.impact_position,
        None if after.impact_time is None else after.impact_time + burn.time,
    )
    return states, burn


# Test code (run using "py -m calc.circular_burn").
if __name__ == "__main__":

    import time

    initial_pos = (-12_000_000.0, 2_000_000.0, 0.0)
    pitch, yaw = np.radians(4.884167401897255), 0.0
    time_step, max_time = 10.0, 100 * 86_400.0

    start = time.perf_counter()
    burn = calculate_circular_burn(Trajectory(initial_pos, 6_500, pitch, yaw), time_step, max_time)
    elapsed = time.perf_counter() - start
    assert burn is not None, "Expected an apoapsis."

    from calc.constants import TITAN_RADIUS_M
    altitude = (np.linalg.norm(burn.position) - TITAN_RADIUS_M) / 1000
    print(f"Apoapsis after {burn.time:,.1f} s at {altitude:,.1f} km altitude, "
          f"delta v = {np.linalg.norm(burn.delta_v):.3f} m/s {burn.delta_v}, "
          f"impulse = {np.linalg.norm(impulse(burn)):,.0f} N s ({elapsed * 1000:.1f} ms)")

    # After the burn the orbit should stay at the apoapsis' distance.
    states, _ = calculate_trajectory_with_burn(Trajectory(initial_pos, 6_500, pitch, yaw), time_step,
                                               burn.time + 5 * 86_400.0)
    after = np.linalg.norm(states.positions[states.times >= burn.time], axis=1)
    print(f"    After the burn the distance from Titan stays within {after.min() / 1000:,.3f} to "
          f"{after.max() / 1000:,.3f} km for 5 days")
