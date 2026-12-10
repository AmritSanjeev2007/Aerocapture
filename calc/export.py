# pyright: standard

""" Saves a trajectory as a CSV file (the panel's Export CSV): a header row, ``#`` comment lines with the inputs and
the outcome, then one row per state, in the calculations' frame.

The header comes first so it's row 1 in Excel, and so ``numpy.loadtxt(path, delimiter=",", skiprows=1)``,
``numpy.genfromtxt(path, delimiter=",", names=True)`` and ``pandas.read_csv(path, comment="#")`` all read it. The
comments have no commas, so Excel keeps each in one cell. """

import re
import time
from pathlib import Path

import numpy as np

from calc.circular_burn import ApoapsisBurn
from calc.constants import TITAN_RADIUS_KM
from calc.trajectory import Trajectory

HEADER = "time_s,x_km,y_km,z_km,vx_m_s,vy_m_s,vz_m_s,altitude_km,speed_m_s"


def vector(values, scale: float = 1.0, digits: int = 6) -> str:
    """ A vector's components, separated by spaces (not commas, see above). """
    return " ".join(f"{v * scale:.{digits}f}" for v in values)


def comments(state: dict, trajectory: Trajectory, burn: ApoapsisBurn | None, outcome: str, time_step: float) -> list[str]:
    """ The inputs (the panel's ``state``) and the ``outcome`` (its description), one ``name = value`` per line. """
    lines = [
        "Titan aerocapture trajectory in the calculations' frame: origin at Titan's centre; +x (roughly) away from the "
        "Sun; +y along Titan's axis of rotation",
        f"exported = {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"position_km = {' '.join(f'{v:g}' for v in state['position_km'])}",
        f"speed_m_s = {state['speed']:g}", f"pitch_deg = {state['pitch']:.9g}", f"yaw_deg = {state['yaw']:.9g}",
        f"drag_coefficient = {state['drag_coefficient']:g}", f"lift_coefficient = {state['lift_coefficient']:g}",
        f"time_step_s = {time_step:g}",
        # Without thousands separators, and with ";" between coordinates, so a comment has no commas.
        *(f"outcome: {re.sub(r'(?<=[0-9]),(?=[0-9]{3})', '', line).replace(', ', '; ')}"
          for line in outcome.splitlines()),
    ]
    if trajectory.impact is not None:
        lines += [f"impact_time_s = {trajectory.impact.time:.6f}",
                  f"impact_position_km = {vector(trajectory.impact.position, 1e-3)}"]
    if burn is not None:
        lines += [f"burn_time_s = {burn.time:.6f}", f"burn_position_km = {vector(burn.position, 1e-3)}",
                  f"burn_delta_v_m_s = {vector(burn.delta_v)}"]
    return lines


def export_csv(folders: list[Path], state: dict, trajectory: Trajectory, burn: ApoapsisBurn | None, outcome: str, time_step: float) -> Path:
    """ Saves the trajectory into the first of the ``folders`` it can write to, under a name with the current time,
    and returns the file's path. Raises the last ``OSError`` if it can't write to any (e.g. none is writable). """

    distance_km = np.linalg.norm(trajectory.positions, axis=1) / 1000
    rows = np.column_stack((
        trajectory.times,
        trajectory.positions / 1000,
        trajectory.velocities,
        distance_km - TITAN_RADIUS_KM,
        np.linalg.norm(trajectory.velocities, axis=1),
    ))
    name = f"trajectory_{time.strftime('%Y%m%d-%H%M%S')}.csv"
    failure = OSError("No folder to export to")

    for folder in folders:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with open(folder / name, "w", newline="", encoding="utf-8") as file:
                file.write(HEADER + "\n")
                file.writelines(f"# {line}\n" for line in comments(state, trajectory, burn, outcome, time_step))
                np.savetxt(file, rows, delimiter=",", fmt="%.10g")
            return folder / name
        except OSError as error:  # e.g. not writable, or the file is open in Excel
            failure = error
    raise failure
