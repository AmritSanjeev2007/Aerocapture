# pyright: standard

""" Every call the app (``main.py``) makes into the calculations: simulating the trajectory from the initial state,
describing its outcome, the circularising burn and the optimization. Nothing here knows about rendering. """

import math

import numpy as np

from calc.circular_burn import ApoapsisBurn, calculate_trajectory_with_burn
from calc.constants import SPACECRAFT_DRAG_COEFFICIENT, SPACECRAFT_LIFT_COEFFICIENT, TITAN_RADIUS_KM
from calc.integrators import rk4
from calc.optimal_angle import apoapsis_after_first_pass, calculate_optimal_angle
from calc.physics import Spacecraft, State, initial_state
from calc.trajectory import Trajectory, calculate_trajectory

INITIAL_STATE = {
    "position_km": [-12_000.0, 2_000.0, 0.0],
    "speed": 6_500.0,
    "pitch": 4.88,
    "yaw": 0.0,
    "lock_pitch": False,
    "lock_yaw": True,
    "apoapsis_km": 9_000.0,
    "circularise": False,
    "drag_coefficient": SPACECRAFT_DRAG_COEFFICIENT,
    "lift_coefficient": SPACECRAFT_LIFT_COEFFICIENT,
}
""" The initial position (km, see ``calc/physics.py`` for the frame), speed (m/s), pitch and yaw (deg), which angle
is held while the other is optimized, the desired apoapsis altitude (km), whether to circularise at the apoapsis, and
the spacecraft's drag and lift coefficients. """
MAX_TIME = 100 * 86_400
""" The simulation stops at impact, or after this long (in s) in case the spacecraft never comes down. """
TIME_STEP = 10.0
""" The interval between each iteration (s), the "resolution" of the simulation. """
SOLVER = rk4(TIME_STEP)
MAX_POINTS = 2_000_000
""" At most this many states of a trajectory are calculated. """
SECOND_GUESS_OFFSET_DEG = 0.0125
""" The secant method needs two initial guesses: the free angle's current value, and this much more. """


def spacecraft(state: dict) -> Spacecraft:
    return Spacecraft(
        drag_coefficient=float(state["drag_coefficient"]),
        lift_coefficient=float(state["lift_coefficient"]),
    )


def starting_state(state: dict) -> State:
    """ The spacecraft's state at t = 0, in SI units. """
    position_m = np.array(state["position_km"], dtype=np.float64) * 1000.0
    return initial_state(position_m, state["speed"], math.radians(state["pitch"]), math.radians(state["yaw"]))


def simulate(state: dict) -> tuple[Trajectory, ApoapsisBurn | None, str]:
    """ The trajectory, the circularising burn (if ``state["circularise"]`` and there is one) and a description of
    the outcome. """

    initial, craft = starting_state(state), spacecraft(state)
    if state["circularise"]:
        path, burn = calculate_trajectory_with_burn(initial, SOLVER, craft, MAX_TIME, MAX_POINTS)
    else:
        path, burn = calculate_trajectory(initial, SOLVER, craft, MAX_TIME, MAX_POINTS), None

    # The apoapsis right after the first atmospheric pass, which is what the optimization targets.
    radius = apoapsis_after_first_pass(initial, spacecraft=craft)
    lines = ["No capture: it misses the atmosphere, crashes or escapes" if radius is None
             else f"Apoapsis after the first pass: {radius / 1000 - TITAN_RADIUS_KM:,.1f} km"]

    end_time = float(path.times[-1]) if len(path) else 0.0
    if path.impact is not None:
        x, y, z = path.impact.position / 1000
        lines.append(f"Impact after {path.impact.time:,.0f} s at ({x:,.1f}, {y:,.1f}, {z:,.1f}) km")
    elif end_time + TIME_STEP > MAX_TIME:
        lines.append(f"No impact within {MAX_TIME / 86_400:g} days")
    else:
        lines.append(f"Cut off after {len(path):,} points ({end_time:,.0f} s)")

    if state["circularise"]: lines += describe_burn(burn)
    return path, burn, "\n".join(lines)


def describe_burn(burn: ApoapsisBurn | None) -> list[str]:
    """ The circularising burn's time, place and thrust direction. """

    if burn is None: return ["No apoapsis to burn at: it misses the atmosphere, crashes or escapes"]

    altitude_km = np.linalg.norm(burn.position) / 1000 - TITAN_RADIUS_KM
    dv = burn.delta_v
    x, y, z = dv / np.linalg.norm(dv)

    return [f"Burn after {burn.time:,.0f} s at {altitude_km:,.1f} km altitude",
            f"Delta v: {np.linalg.norm(dv):,.2f} m/s = ({dv[0]:,.2f}, {dv[1]:,.2f}, {dv[2]:,.2f}) m/s",
            f"Thrust direction: ({x:.4f}, {y:.4f}, {z:.4f})",
            f"Impulse: {np.linalg.norm(burn.impulse):,.0f} N s (impulsive burn)"]


def optimise(state: dict) -> tuple[str, float]:
    """ Solves for whichever angle isn't locked (in deg), from the guesses: the free angle's current value and
    ``SECOND_GUESS_OFFSET_DEG`` more. Raises ValueError / ArithmeticError when it can't. """

    free = "pitch" if state["lock_yaw"] else "yaw"
    fixed = "yaw" if free == "pitch" else "pitch"

    guesses = (math.radians(state[free]), math.radians(state[free] + SECOND_GUESS_OFFSET_DEG))
    position_m = np.array(state["position_km"], dtype=np.float64) * 1000.0
    pitch, yaw = calculate_optimal_angle(
        state["apoapsis_km"] * 1000.0,
        position_m,
        state["speed"],
        guesses,
        **{fixed: math.radians(state[fixed])},
        spacecraft=spacecraft(state),
    )

    return free, math.degrees(pitch if free == "pitch" else yaw)
