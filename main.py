# pyright: standard

""" The main entry point into the program: the window and the control panel.

    calc/mission.py    every calculation the app needs (trajectory, outcome, burn, optimization)
    display/scene.py   the 3D scene, made of Ursina entities
    display/constants.py

Hold the right mouse button to orbit, the middle one to pan, and scroll to zoom. Home recentres on Titan.

The calculations are compiled by Numba the first time they run (about ten seconds), and the compiled code is cached,
so later starts are quick. """

import argparse
import os
import sys
import threading
import time
from pathlib import Path

START = time.perf_counter()

if getattr(sys, "frozen", False):
    # Packaged into an .exe (see Aerocapture.spec): cache Numba's compiled code where the user can write.
    os.environ.setdefault("NUMBA_CACHE_DIR", str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Aerocapture" / "numba"))

from panda3d.core import Filename, loadPrcFileData
loadPrcFileData("", "driver-generate-mipmaps 1")  # Let the GPU make the mipmaps of the large maps.
from ursina import Button, Entity, InputField, Quad, Slider, Text, Ursina, camera, color

from calc import mission
from display.constants import CITATIONS_PATH, INITIAL_WINDOW_SIZE, UI_REFERENCE_HEIGHT
from display.scene import Scene

parser = argparse.ArgumentParser(description="Aerocapture of a spacecraft at Titan.")
parser.add_argument("--screenshot", type=Path, help="save a screenshot here once started, then quit")
args = parser.parse_args()

app = Ursina(title="Titan Aerocapture", size=INITIAL_WINDOW_SIZE, development_mode=False, vsync=True)
state = dict(mission.INITIAL_STATE, position_km=list(mission.INITIAL_STATE["position_km"]))

# ---- The control panel ------------------------------------------------------------------------------------------

# Ursina's UI camera shows one unit per window height, so the UI would grow with the window. ``keep_ui_size`` widens
# that camera's view instead, so one unit is always UI_REFERENCE_HEIGHT pixels. (Scaling the widgets' parent doesn't
# work: Ursina's buttons resize their labels in absolute units when hovered.) The widgets sit under two anchors,
# pinned to the top right and bottom left corners.
panel, corner = Entity(parent=camera.ui), Entity(parent=camera.ui)
scene = Scene(corner)
LEFT, TOP, ROW = -0.6, -0.04, 0.034  # relative to the top right corner


def label(text, row, x=0.0, scale=0.85):
    return Text(text, parent=panel, position=(LEFT + x, TOP - row * ROW), origin=(-0.5, 0), scale=scale)


def button(text, row, on_click=lambda: None):
    return Button(text, parent=panel, scale=(0.3, 0.03), position=(LEFT + 0.15, TOP - row * ROW), text_size=0.85,
                  color=color.gray, highlight_color=color.light_gray, highlight_scale=1, pressed_scale=1,
                  on_click=on_click)


def checkbox(text, row, value, on_change, x=0.0):
    """ A small box, filled blue when ticked. ``box.set(value)`` changes it without calling ``on_change``. """
    box = Button(parent=panel, model=Quad(radius=0.25), scale=0.02, position=(LEFT + x + 0.012, TOP - row * ROW),
                 highlight_scale=1, pressed_scale=1)
    box.set = lambda on: (setattr(box, "value", on), setattr(box, "color", color.azure if on else color.gray))
    box.on_click = lambda: (box.set(not box.value), on_change(box.value))
    box.set(value)
    label(text, row, x + 0.035)
    return box


def number(text, row, key, x=0.17, width=0.2, index=None):
    """ A text field for ``state[key]`` (or ``state[key][index]``), applied when Enter is pressed. """
    value = state[key] if index is None else state[key][index]
    field = InputField(default_value=f"{value:g}", parent=panel, scale=(width, 0.028),
                       position=(LEFT + x + width / 2, TOP - row * ROW), character_limit=14)
    field.text_field.scale *= 0.7  # Its monospace font (needed for the cursor) is larger than the labels'.
    field.limit_content_to = "0123456789.-"
    field.submit_on = ["enter"]

    def submit():
        try:
            new = float(field.text)
        except ValueError:
            return
        if index is None:
            state[key] = new
        else:
            state[key][index] = new
        if key != "apoapsis_km":
            simulate()

    field.on_submit = submit
    if text:
        label(text, row)
    return field


def shower(*entities):
    return lambda on: [setattr(entity, "enabled", on) for entity in entities]


Entity(parent=panel, model="quad", color=color.black66, z=1, origin=(-0.5, 0.5), position=(LEFT - 0.02, TOP + 0.03),
       scale=(0.62, 28.7 * ROW))  # A backdrop, so the panel stays readable over the planets.
label("Display", 0, scale=1.05)
checkbox("Saturn", 1, True, shower(scene.saturn))
checkbox("Starfield", 2, True, shower(scene.sky))
checkbox("Trajectory", 3, True, shower(scene.trajectory, scene.burn))
checkbox("Axes", 4, True, shower(scene.axes, *scene.axis_labels))
checkbox("Citations", 5, True, lambda on: setattr(citations, "enabled", on))
# Not given a ``scale``: Ursina's Slider then can't be clicked or dragged (its colliders stop being hit).
star_slider = Slider(0, 4, default=1, dynamic=True, text="Stars", parent=panel, x=LEFT + 0.075, y=TOP - 6.2 * ROW,
                     on_value_changed=lambda: setattr(scene.sky, "color", color.Color(*[star_slider.value] * 3, 1)))
star_slider.bg.color = color.gray
star_slider.label.scale = 0.85  # the same size as the other labels
altitude_text, fps_text = label("", 7.3), label("", 8.3)
button("Recentre on Titan", 9.5, scene.recentre)

label("Trajectory", 11, scale=1.05)
label("Position (km)", 12)
for i in range(3):
    number("", 13, "position_km", x=i * 0.19, width=0.18, index=i)
number("Speed (m/s)", 14, "speed")
drag_field = number("Drag coeff. C_D", 15, "drag_coefficient")
lift_field = number("Lift coeff. C_L", 16, "lift_coefficient")
pitch_field = number("Pitch (deg)", 17, "pitch")
yaw_field = number("Yaw (deg)", 18, "yaw")
lock_pitch = checkbox("Lock", 17, state["lock_pitch"], lambda on: lock("pitch", on), x=0.4)
lock_yaw = checkbox("Lock", 18, state["lock_yaw"], lambda on: lock("yaw", on), x=0.4)
number("Apoapsis (km)", 19, "apoapsis_km")
optimise_button = button("Optimize", 20.2)
checkbox("Circularise at the apoapsis", 21.4, state["circularise"], lambda on: (state.update(circularise=on), simulate()))
status_text = Text("", parent=panel, position=(LEFT, TOP - 22.3 * ROW), origin=(-0.5, 0.5), scale=0.75)
outcome_text = Text("", parent=panel, position=(LEFT, TOP - 23.7 * ROW), origin=(-0.5, 0.5), scale=0.75)
citations = Text("\n".join(line.strip() for line in CITATIONS_PATH.read_text(encoding="utf-8").splitlines()
                           if line.strip() and not line.startswith("Retrieved from")),
                 parent=corner, position=(0.01, 0.06), origin=(-0.5, 0), scale=0.7)


def lock(which, on):
    """ Only one angle is locked: it's held constant while the other is optimized. """
    state[f"lock_{which}"] = on
    other = "yaw" if which == "pitch" else "pitch"
    if on and state[f"lock_{other}"]:
        (lock_yaw if other == "yaw" else lock_pitch).set(False)
        state[f"lock_{other}"] = False


def keep_ui_size():
    width, height = app.win.getXSize(), app.win.getYSize()
    half_width, half_height = width / UI_REFERENCE_HEIGHT / 2, height / UI_REFERENCE_HEIGHT / 2
    camera.ui_lens.set_film_size(2 * half_width * camera.ui.scale_x, 2 * half_height * camera.ui.scale_y)
    panel.position, corner.position = (half_width, half_height), (-half_width, -half_height)


# ---- The calculations -------------------------------------------------------------------------------------------

def simulate():
    """ Calculates and shows the trajectory for the current initial state, and describes its outcome. """
    path, burn, description = mission.simulate(state)
    scene.set_trajectory(path.positions, path.times)
    scene.set_burn(burn)
    outcome_text.text = description


optimiser = {"thread": None, "result": None}


def start_optimisation():
    """ Finds the free angle giving the desired apoapsis on a background thread, so the window stays responsive.
    The result is applied in ``update``. """
    if not (state["lock_pitch"] or state["lock_yaw"]):
        status_text.text = "Lock the pitch or the yaw first"
        return
    if optimiser["thread"] is not None:
        return
    status_text.text = f"Optimizing the {'pitch' if state['lock_yaw'] else 'yaw'}..."
    snapshot = dict(state, position_km=list(state["position_km"]))

    def work():
        try:
            optimiser["result"] = mission.optimise(snapshot)
        except (ValueError, ArithmeticError) as error:
            # The secant method needs the current angle to give a captured orbit, which only happens in a narrow range.
            optimiser["result"] = f"{error}\nMove the free angle until the outcome shows an apoapsis, then retry."

    optimiser["thread"] = threading.Thread(target=work, daemon=True)
    optimiser["thread"].start()


def apply_optimisation():
    if optimiser["thread"] is None or optimiser["thread"].is_alive():
        return
    result, optimiser["thread"], optimiser["result"] = optimiser["result"], None, None
    if isinstance(result, str):
        status_text.text = result
        return
    name, angle = result
    state[name] = angle
    (pitch_field if name == "pitch" else yaw_field).text = f"{angle:.6f}"
    status_text.text = f"Optimal {name}: {angle:.6f} deg"
    simulate()


optimise_button.on_click = start_optimisation

# ---- Keyboard and per-frame updates ------------------------------------------------------------------------------

def input(key):
    """ Home recentres on Titan and Escape quits. """
    if key == "home":
        scene.recentre()
    elif key == "escape":
        app.userExit()


def update():
    keep_ui_size()
    apply_optimisation()
    scene.update()
    altitude_text.text = f"Camera altitude: {scene.camera_altitude_km:,.0f} km"
    fps_text.text = f"{1 / max(time.perf_counter() - update.last, 1e-6):.0f} FPS"
    update.last = time.perf_counter()


update.last = time.perf_counter()
simulate()


def first_frame(task):
    print(f"Started in {time.perf_counter() - START:.1f} s")
    if args.screenshot:
        app.win.saveScreenshot(Filename.fromOsSpecific(str(args.screenshot.resolve())))
        print(f"Saved {args.screenshot}")
        app.userExit()
    return task.done


app.taskMgr.doMethodLater(3.0 if args.screenshot else 0.0, first_frame, "first frame")
app.run()
