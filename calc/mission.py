# pyright: standard

""" Every call the app (``main.py``) makes into the calculations: simulating the trajectory from the initial state,
describing its outcome, the circularising burn and the optimization. Nothing here knows about rendering. """

import math

import numpy as np

from calc.circular_burn import ApoapsisBurn, calculate_trajectory_with_burn, impulse
from calc.constants import SPACECRAFT_DRAG_COEFFICIENT, SPACECRAFT_LIFT_COEFFICIENT, TITAN_RADIUS_KM
from calc.optimal_angle import apoapsis_radius, calculate_optimal_angle
from calc.trajectory import Trajectory, TrajectoryArrays

INITIAL_STATE = dict(position_km=[-12_000.0, 2_000.0, 0.0], speed=6_500.0, pitch=4.88, yaw=0.0,
                     lock_pitch=False, lock_yaw=True, apoapsis_km=9_000.0, circularise=False,
                     drag_coefficient=SPACECRAFT_DRAG_COEFFICIENT, lift_coefficient=SPACECRAFT_LIFT_COEFFICIENT)
""" The initial position (km, see ``trajectory.py`` for the frame), speed (m/s), pitch and yaw (deg), which angle is
held while the other is optimized, the desired apoapsis altitude (km), whether to circularise at the apoapsis, and
the spacecraft's drag and lift coefficients. """
MAX_TIME = 100 * 86_400
""" The simulation stops at impact, or after this long (in s) in case the spacecraft never comes down. """
TIME_STEP = 10.0
""" The interval between each iteration (s), the "resolution" of the simulation. """
MAX_POINTS = 2_000_000
""" At most this many states of a trajectory are calculated. """
SECOND_GUESS_OFFSET_DEG = 0.0125
""" The secant method needs two initial guesses: the free angle's current value, and this much more. """


def simulate(state: dict) -> tuple[TrajectoryArrays, ApoapsisBurn | None, str]:
    """ The trajectory, the circularising burn (if ``state["circularise"]`` and there is one) and a description of
    the outcome. """
    position_m = tuple(np.array(state["position_km"]) * 1000.0)
    pitch, yaw = math.radians(state["pitch"]), math.radians(state["yaw"])

    coefficients = dict(drag_coefficient=state["drag_coefficient"], lift_coefficient=state["lift_coefficient"])
    trajectory = Trajectory(position_m, state["speed"], pitch, yaw, **coefficients)  # makes the velocity
    if state["circularise"]:
        path, burn = calculate_trajectory_with_burn(trajectory, TIME_STEP, MAX_TIME, MAX_POINTS)
    else:
        path, burn = trajectory.calculate_trajectory(TIME_STEP, MAX_TIME, MAX_POINTS), None

    # The apoapsis right after the first atmospheric pass, which is what the optimization targets.
    radius = apoapsis_radius(position_m, state["speed"], pitch, yaw, **coefficients)
    lines = ["No capture: it misses the atmosphere, crashes or escapes" if radius is None
             else f"Apoapsis after the first pass: {radius / 1000 - TITAN_RADIUS_KM:,.1f} km"]

    end_time = float(path.times[-1]) if len(path) else 0.0
    if path.impact_position is not None and path.impact_time is not None:
        x, y, z = path.impact_position / 1000
        lines.append(f"Impact after {path.impact_time:,.0f} s at ({x:,.1f}, {y:,.1f}, {z:,.1f}) km")
    elif end_time + TIME_STEP > MAX_TIME:
        lines.append(f"No impact within {MAX_TIME / 86_400:g} days")
    else:
        lines.append(f"Cut off after {len(path):,} points ({end_time:,.0f} s)")

    if state["circularise"]:
        lines += describe_burn(burn)
    return path, burn, "\n".join(lines)


def describe_burn(burn: ApoapsisBurn | None) -> list[str]:
    """ The circularising burn's time, place and thrust direction. """
    if burn is None:
        return ["No apoapsis to burn at: it misses the atmosphere, crashes or escapes"]
    altitude_km = np.linalg.norm(burn.position) / 1000 - TITAN_RADIUS_KM
    dv = burn.delta_v
    x, y, z = dv / np.linalg.norm(dv)
    return [f"Burn after {burn.time:,.0f} s at {altitude_km:,.1f} km altitude",
            f"Delta v: {np.linalg.norm(dv):,.2f} m/s = ({dv[0]:,.2f}, {dv[1]:,.2f}, {dv[2]:,.2f}) m/s",
            f"Thrust direction: ({x:.4f}, {y:.4f}, {z:.4f})",
            f"Impulse: {np.linalg.norm(impulse(burn)):,.0f} N s (impulsive burn)"]


def optimise(state: dict) -> tuple[str, float]:
    """ Solves for whichever angle isn't locked (in deg), from the guesses: the free angle's current value and
    ``SECOND_GUESS_OFFSET_DEG`` more. Raises ValueError / ArithmeticError when it can't. """
    position_m = tuple(np.array(state["position_km"]) * 1000.0)
    solve_for_pitch = state["lock_yaw"]
    pitch, yaw = math.radians(state["pitch"]), math.radians(state["yaw"])
    free = pitch if solve_for_pitch else yaw
    guesses = (free, free + math.radians(SECOND_GUESS_OFFSET_DEG))
    fixed = {"yaw": yaw} if solve_for_pitch else {"pitch": pitch}
    angles = calculate_optimal_angle(state["apoapsis_km"] * 1000.0, position_m, state["speed"], guesses, **fixed,
                                     drag_coefficient=state["drag_coefficient"],
                                     lift_coefficient=state["lift_coefficient"])
    return ("pitch" if solve_for_pitch else "yaw"), math.degrees(angles.x if solve_for_pitch else angles.y)
