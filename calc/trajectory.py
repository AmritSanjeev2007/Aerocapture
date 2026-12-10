# pyright: standard

""" Flying the spacecraft: stepping its state forward (with any ``Solver``) until something happens, and pinning
down exactly when it happened.

    ``calculate_trajectory``  every state until it hits Titan (or runs out of time or points)
    ``leave_atmosphere``      the first state out of the atmosphere after the first pass
    ``first_apoapsis``        the highest point of the orbit after the first pass

When something happens during a step (the spacecraft goes below the surface, or stops climbing), ``locate`` bisects
the length of that step to find when. All quantities are in SI units (m, m/s, s), see ``calc/physics.py``. """

from dataclasses import dataclass

import numpy as np
from numba import njit
from numpy.typing import NDArray

from calc.integrators import Solver, advance, runge_kutta_step
from calc.orbit import specific_energy
from calc.physics import ATMOSPHERE_RADIUS_M, Spacecraft, State, is_inside_titan, radial_speed
from calc.vectors import magnitude

MAX_POINTS = 2_000_000
""" By default, at most this many states of a trajectory are recorded. """

SURFACE, APOAPSIS = 0, 1
""" The events ``locate`` can find: reaching Titan's surface, and reaching the apoapsis (no longer climbing). """


@dataclass(frozen=True)
class Trajectory:
    """ The spacecraft's states, from the initial one, and where it hit Titan (if it did). """

    positions: NDArray[np.float64]
    """ (N, 3) positions in m. """
    velocities: NDArray[np.float64]
    """ (N, 3) velocities in m/s. """
    times: NDArray[np.float64]
    """ (N,) times in s. They're evenly spaced only with a fixed time step. """
    impact: State | None
    """ Where and when it reached Titan's surface (``None`` if it didn't). It's between the last two states, so it
    isn't one of them. """
    evaluations: int
    """ How many times the acceleration was calculated, a measure of the work done. """

    def __len__(self) -> int:
        return len(self.times)

    def followed_by(self, later: "Trajectory") -> "Trajectory":
        """ This trajectory's states, then the ``later`` one's (e.g. after a burn), which ends the trajectory. """
        return Trajectory(
            np.concatenate((self.positions, later.positions)),
            np.concatenate((self.velocities, later.velocities)),
            np.concatenate((self.times, later.times)),
            later.impact,
            self.evaluations + later.evaluations,
        )


# ---- The loops, compiled with Numba -------------------------------------------------------------------------------

@njit(cache=True)
def has_happened(event: int, state: State) -> bool:
    """ Whether the ``event`` (``SURFACE`` or ``APOAPSIS``) has happened by ``state``. """
    if event == SURFACE:
        return is_inside_titan(state.position)
    return radial_speed(state) <= 0.0


@njit(cache=True)
def locate(event: int, before: State, after: State, dt: float, solver: Solver, spacecraft: Spacecraft) -> State:
    """ The state at which the ``event`` happens, during the step of length ``dt`` from ``before`` (when it hadn't
    happened) to ``after`` (when it had), by bisecting the length of the step. Returns the earliest state found at
    which it had happened, to within the precision of a double. """
    low, high = 0.0, dt
    for _ in range(64):
        middle = 0.5 * (low + high)
        if not low < middle < high:
            break  # The step can't be split any finer.
        trial, _ = runge_kutta_step(before, middle, solver, spacecraft)
        if has_happened(event, trial):
            high, after = middle, trial
        else:
            low = middle
    return after


@njit(cache=True)
def grow(array: NDArray[np.float64], rows: int) -> NDArray[np.float64]:
    """ A copy of the 2D ``array`` with room for ``rows`` rows. """
    grown = np.empty((rows, array.shape[1]))
    grown[:len(array)] = array
    return grown


@njit(cache=True, nogil=True)
def integrate(initial: State, solver: Solver, spacecraft: Spacecraft, max_time: float, max_points: int):
    """ Steps from the ``initial`` state, recording every state while the spacecraft is above Titan's surface and the
    time is at most ``max_time`` (s), up to ``max_points`` states. Returns the states as rows of (x, y, z, vx, vy, vz,
    t), the state at which it reached the surface (``initial`` if it didn't), whether it did, and how many times the
    acceleration was calculated. ``nogil`` lets it run alongside the window on another thread. """
    states = np.empty((min(max_points, 4096), 7))  # The number of steps isn't known in advance, so this grows.
    state, dt = initial, solver.time_step
    previous, dt_taken = initial, dt  # The last state recorded and the step taken from it.
    count = evaluations = 0

    while count < max_points and state.time <= max_time and not is_inside_titan(state.position):
        if count == len(states):
            states = grow(states, min(2 * count, max_points))
        states[count, :3], states[count, 3:6], states[count, 6] = state.position, state.velocity, state.time
        count += 1

        previous = state
        state, dt_taken, dt, tries = advance(state, dt, solver, spacecraft)
        evaluations += tries * (6 if solver.adaptive else 4)  # RKF45 has 6 stages, RK4 4

    hit = is_inside_titan(state.position)
    impact = initial
    if hit:  # Unless it started inside, the surface was crossed during the last step.
        impact = state if count == 0 else locate(SURFACE, previous, state, dt_taken, solver, spacecraft)
    return states[:count].copy(), impact, hit, evaluations


@njit(cache=True, nogil=True)
def leave_atmosphere(initial: State, solver: Solver, spacecraft: Spacecraft, max_time: float):
    """ Flies through the first atmospheric pass. Returns whether the spacecraft came out of the atmosphere, the first
    state outside it, and the time step to try next. It doesn't come out if it misses the atmosphere, crashes, or is
    still inside after ``max_time`` (s). """
    state, dt = initial, solver.time_step
    has_entered = False
    while state.time <= max_time and not is_inside_titan(state.position):
        if magnitude(state.position) < ATMOSPHERE_RADIUS_M:
            has_entered = True
        elif has_entered:
            return True, state, dt
        elif radial_speed(state) > 0:
            break  # Moving away from Titan without having entered: the closest approach missed the atmosphere.
        state, _, dt, _ = advance(state, dt, solver, spacecraft)
    return False, state, dt


@njit(cache=True, nogil=True)
def first_apoapsis(initial: State, solver: Solver, spacecraft: Spacecraft, max_time: float):
    """ Whether there's an apoapsis after the first atmospheric pass, and the state there, found by bisecting the
    step during which the spacecraft stops climbing. There isn't one if it misses the atmosphere, crashes, escapes or
    doesn't get there within ``max_time`` (s). """
    came_out, state, dt = leave_atmosphere(initial, solver, spacecraft, max_time)
    if not came_out or specific_energy(state) >= 0:  # From here only gravity acts, so it escapes with energy >= 0.
        return False, state

    while state.time <= max_time and not is_inside_titan(state.position):
        next_state, dt_taken, dt, _ = advance(state, dt, solver, spacecraft)
        if radial_speed(state) > 0 and radial_speed(next_state) <= 0:
            return True, locate(APOAPSIS, state, next_state, dt_taken, solver, spacecraft)
        state = next_state
    return False, state


# ---- Called from Python -------------------------------------------------------------------------------------------

def calculate_trajectory(initial: State, solver: Solver, spacecraft: Spacecraft = Spacecraft(),
                         max_time: float = 86_400.0, max_points: int = MAX_POINTS) -> Trajectory:
    """ The states from ``initial`` while the spacecraft is above Titan's surface, until ``max_time`` (s) and for at
    most ``max_points`` states (see ``integrate``). """
    initial = State(np.ascontiguousarray(initial.position, dtype=np.float64),
                    np.ascontiguousarray(initial.velocity, dtype=np.float64), float(initial.time))
    states, impact, hit, evaluations = integrate(initial, solver, spacecraft, float(max_time), max(int(max_points), 0))
    return Trajectory(states[:, :3], states[:, 3:6], states[:, 6], impact if hit else None, evaluations)
