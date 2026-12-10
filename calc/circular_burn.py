# pyright: standard

""" The burn at the apoapsis which turns the orbit after the atmospheric pass into a circular one, and the
trajectory with that burn.

The trajectory is integrated through the first atmospheric pass and on until the spacecraft stops climbing, the
apoapsis is pinned down by bisecting the last step (``calc.trajectory.first_apoapsis``), and the burn is the change of
velocity to the circular orbit's there (``calc.orbit.circularising_delta_v``). The burn is impulsive
(instantaneous). All quantities are in SI units (m, m/s, s). """

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from calc.integrators import Solver
from calc.orbit import circularising_delta_v
from calc.physics import Spacecraft, State
from calc.trajectory import MAX_POINTS, Trajectory, calculate_trajectory, first_apoapsis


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
    mass_kg: float
    """ The spacecraft's mass. """

    @property
    def state_after(self) -> State:
        """ The state just after the burn, at the start of the circular orbit. """
        return State(self.position, self.velocity + self.delta_v, self.time)

    @property
    def impulse(self) -> NDArray[np.float64]:
        """ The impulse (the thrust integrated over the burn) the engine must give, m * delta v, in N s. The thrust
        points along it, and for a burn lasting ``t`` seconds its average magnitude is ``|impulse| / t``. """
        return self.mass_kg * self.delta_v


def calculate_circular_burn(initial: State, solver: Solver, spacecraft: Spacecraft, max_time: float) -> ApoapsisBurn | None:
    """ The burn which circularises the orbit at the first apoapsis after the atmospheric pass, or ``None`` if there's
    no such apoapsis within ``max_time`` (s) (it misses the atmosphere, crashes or escapes). """

    found, apoapsis = first_apoapsis(initial, solver, spacecraft, float(max_time))

    if not found: return None
    return ApoapsisBurn(apoapsis.position, apoapsis.velocity, float(apoapsis.time), circularising_delta_v(apoapsis), spacecraft.mass_kg)


def calculate_trajectory_with_burn(
    initial: State, solver: Solver, spacecraft = Spacecraft(),
    max_time = 86_400.0, max_points = MAX_POINTS
) -> tuple[Trajectory, ApoapsisBurn | None]:
    """ Like ``calculate_trajectory``, but with the circularising burn at the first apoapsis after the atmospheric
    pass: the states up to the apoapsis, then the circular orbit from there. If there's no apoapsis, it's the
    trajectory without a burn, and the burn is ``None``. """

    burn = calculate_circular_burn(initial, solver, spacecraft, max_time)
    if burn is None:
        return calculate_trajectory(initial, solver, spacecraft, max_time, max_points), None

    # The burn is found with the same steps, so the states before it are exactly the ones without the burn.
    before = calculate_trajectory(initial, solver, spacecraft, burn.time, max_points)
    after = calculate_trajectory(burn.state_after, solver, spacecraft, max_time, max_points - len(before))
    return before.followed_by(after), burn


# Test code (run using "py -m calc.circular_burn").
if __name__ == "__main__":
    import math
    import time

    from calc.constants import TITAN_RADIUS_M
    from calc.integrators import rk4
    from calc.physics import initial_state

    initial = initial_state((-12_000_000.0, 2_000_000.0, 0.0), 6_500, math.radians(4.884167401897255), 0.0)
    solver = rk4(10.0)

    start = time.perf_counter()
    burn = calculate_circular_burn(initial, solver, Spacecraft(), 100 * 86_400.0)
    elapsed = time.perf_counter() - start
    assert burn is not None, "Expected an apoapsis."

    altitude = (np.linalg.norm(burn.position) - TITAN_RADIUS_M) / 1000
    print(f"Apoapsis after {burn.time:,.1f} s at {altitude:,.1f} km altitude, "
          f"delta v = {np.linalg.norm(burn.delta_v):.3f} m/s {burn.delta_v}, "
          f"impulse = {np.linalg.norm(burn.impulse):,.0f} N s ({elapsed * 1000:.1f} ms)")

    # After the burn the orbit should stay at the apoapsis' distance.
    states, _ = calculate_trajectory_with_burn(initial, solver, max_time=burn.time + 5 * 86_400.0)
    after = np.linalg.norm(states.positions[states.times >= burn.time], axis=1)
    print(f"    After the burn the distance from Titan stays within {after.min() / 1000:,.3f} to "
          f"{after.max() / 1000:,.3f} km for 5 days")
