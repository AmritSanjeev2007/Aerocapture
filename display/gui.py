# pyright: standard

""" The control panel on the right of the window, the camera's altitude and frame rate, and the texture citations.

The panel edits the mission's state (a dict, see ``calc/mission.py``) in place, and calls back into the program when
something changes (``on_change``) or a button is pressed, so it doesn't depend on the calculations.

Ursina's UI camera shows one unit per window height, so the UI would grow with the window. ``Gui.update`` widens
that camera's view instead, so one unit is always ``UI_REFERENCE_HEIGHT`` pixels. (Scaling the widgets' parent doesn't
work: Ursina's buttons resize their labels in absolute units when hovered.) The widgets sit under two anchors,
pinned to the top right and bottom left corners. """

import time

from typing import Callable

from ursina import Button, Entity, InputField, Quad, Slider, Text, application, camera, color

from .constants import CITATIONS_PATH, UI_REFERENCE_HEIGHT

LEFT, TOP, ROW = -0.6, -0.04, 0.034
""" The panel's left edge and top, and the height of a row, in UI units relative to the top right corner. """


def enabler(*entities: Entity) -> Callable[[bool], None]:
    """ A function which shows (``True``) or hides (``False``) all the ``entities``. """
    def enable(on: bool) -> None:
        for entity in entities:
            entity.enabled = on
    return enable


def read_citations() -> str:
    """ The attributions in ``assets/CITATIONS``, without the "Retrieved from" lines. """
    lines = (line.strip() for line in CITATIONS_PATH.read_text(encoding="utf-8").splitlines())
    return "\n".join(line for line in lines if line and not line.startswith("Retrieved from"))


class Gui:
    def __init__(self, state: dict) -> None:
        """ Creates the UI's two anchors. Call ``create_panel`` once the scene exists (its axes gizmo sits in the bottom
        left corner, ``self.bottom_left``). """
        self.state = state
        self.top_right, self.bottom_left = Entity(parent=camera.ui), Entity(parent=camera.ui)
        self._last_frame = time.perf_counter()

    # ---- Widgets ------------------------------------------------------------------------------------------------

    def add_label(self, text, row, x=0.0, scale=0.85):
        return Text(text, parent=self.top_right, position=(LEFT + x, TOP - row * ROW), origin=(-0.5, 0), scale=scale)

    def add_paragraph(self, row):
        """ Text of any number of lines, hanging down from the ``row``. """
        return Text("", parent=self.top_right, position=(LEFT, TOP - row * ROW), origin=(-0.5, 0.5), scale=0.75)

    def add_button(self, text, row, on_click: Callable[[], None] = lambda: None, x=0.0, width=0.3):
        return Button(text, parent=self.top_right, scale=(width, 0.03),
                      position=(LEFT + x + width / 2, TOP - row * ROW), text_size=0.85, color=color.gray,
                      highlight_color=color.light_gray, highlight_scale=1, pressed_scale=1, on_click=on_click)

    def add_checkbox(self, text, row, value, on_change, x=0.0):
        """ A small box, filled blue when ticked. ``box.set(value)`` changes it without calling ``on_change``. """
        box = Button(parent=self.top_right, model=Quad(radius=0.25), scale=0.02,
                     position=(LEFT + x + 0.012, TOP - row * ROW), highlight_scale=1, pressed_scale=1)
        box.set = lambda on: (setattr(box, "value", on), setattr(box, "color", color.azure if on else color.gray))
        box.on_click = lambda: (box.set(not box.value), on_change(box.value))
        box.set(value)
        self.add_label(text, row, x + 0.035)
        return box

    def add_number_input(self, text, row, key, x=0.17, width=0.2, index=None, recalculate=True):
        """ A text field for ``state[key]`` (or ``state[key][index]``), applied when Enter is pressed. The trajectory
        is then recalculated, unless ``recalculate`` is false (for an input it doesn't depend on). """
        state = self.state
        value = state[key] if index is None else state[key][index]
        field = InputField(default_value=f"{value:g}", parent=self.top_right, scale=(width, 0.028),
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
            if recalculate:
                self.on_change()

        field.on_submit = submit
        if text:
            self.add_label(text, row)
        return field

    # ---- The panel ----------------------------------------------------------------------------------------------

    def create_panel(self, scene, on_change: Callable[[], None], on_optimise: Callable[[], None],
                     on_compare: Callable[[], None], on_export: Callable[[], None]) -> None:
        """ Creates the widgets. ``on_change`` is called when the initial state changes (so the trajectory should be
        recalculated), ``on_optimise`` when Optimize is pressed, ``on_compare`` when Compare solvers is pressed, and
        ``on_export`` when Export CSV is pressed. """
        self.on_change = on_change
        state = self.state

        # A backdrop, so the panel stays readable.
        Entity(
            parent=self.top_right,
            model="quad",
            color=color.black66,
            z=1,
            origin=(-0.5, 0.5),
            position=(LEFT - 0.02, TOP + 0.03),
            scale=(0.62, 28.7 * ROW),
        )

        self.add_label("Display", 0, scale=1.05)
        self.add_checkbox("Saturn", 1, True, enabler(scene.saturn))
        self.add_checkbox("Haze", 1, True, enabler(scene.haze), x=0.3)
        self.add_checkbox("Starfield", 2, True, enabler(scene.sky))
        self.add_checkbox("Trajectory", 3, True, enabler(scene.trajectory, scene.burn))
        self.add_checkbox("Axes", 4, True, enabler(scene.axes, *scene.axis_labels))
        self.citations = Text(read_citations(), parent=self.bottom_left, position=(0.01, 0.06), origin=(-0.5, 0), scale=0.7)
        self.add_checkbox("Citations", 5, True, enabler(self.citations))

        # Not given a ``scale``: Ursina's Slider then can't be clicked or dragged (its colliders stop being hit).
        stars = Slider(0, 4, default=1, dynamic=True, text="Stars", parent=self.top_right, x=LEFT + 0.075,
                       y=TOP - 6.2 * ROW)
        stars.on_value_changed = lambda: setattr(scene.sky, "color", color.Color(*[stars.value] * 3, 1))
        stars.bg.color = color.gray
        stars.label.scale = 0.85  # the same size as the other labels
        self.altitude_text, self.fps_text = self.add_label("", 7.3), self.add_label("", 8.3)

        self.add_button("Recentre on Titan", 9.5, scene.recentre)
        self.add_label("Trajectory", 11, scale=1.05)
        self.add_label("Position (km)", 12)
        for i in range(3):
            self.add_number_input("", 13, "position_km", x=i * 0.19, width=0.18, index=i)
        self.add_number_input("Speed (m/s)", 14, "speed")
        self.add_number_input("Drag coeff. C_D", 15, "drag_coefficient")
        self.add_number_input("Lift coeff. C_L", 16, "lift_coefficient")
        self.angle_fields = {
            "pitch": self.add_number_input("Pitch (deg)", 17, "pitch"),
            "yaw": self.add_number_input("Yaw (deg)", 18, "yaw"),
        }
        self.locks = {
            "pitch": self.add_checkbox("Lock", 17, state["lock_pitch"], lambda on: self.lock("pitch", on), x=0.4),
            "yaw": self.add_checkbox("Lock", 18, state["lock_yaw"], lambda on: self.lock("yaw", on), x=0.4),
        }
        self.add_number_input("Apoapsis (km)", 19, "apoapsis_km", recalculate=False)  # Only for the optimization
        self.add_button("Optimize", 20.2, on_optimise, width=0.28)
        self.add_button("Compare solvers", 20.2, on_compare, x=0.3, width=0.28)
        self.add_checkbox("Circularise at the apoapsis", 21.4, state["circularise"],
                          lambda on: (state.update(circularise=on), self.on_change()))
        self.add_button("Export CSV", 21.4, on_export, x=0.36, width=0.22)
        self.status_text, self.outcome_text = self.add_paragraph(22.3), self.add_paragraph(23.7)

    def lock(self, which: str, on: bool) -> None:
        """ Only one angle is locked: it's held constant while the other is optimized. """
        self.state[f"lock_{which}"] = on
        other = "yaw" if which == "pitch" else "pitch"
        if on and self.state[f"lock_{other}"]:
            self.locks[other].set(False)
            self.state[f"lock_{other}"] = False

    # ---- What the program shows in it ---------------------------------------------------------------------------

    def show_outcome(self, text: str) -> None:
        self.outcome_text.text = text

    def show_status(self, text: str) -> None:
        """ The line under Optimize: what it (or the solver comparison) is doing, its result or its error. """
        self.status_text.text = text

    def show_angle(self, name: str, angle_deg: float) -> None:
        """ Puts an optimized ``"pitch"`` or ``"yaw"`` into its field. """
        self.angle_fields[name].text = f"{angle_deg:.6f}"

    def update(self, camera_altitude_km: float) -> None:
        """ Called every frame: keeps the UI's size in pixels, and shows the camera's altitude and the frame rate. """
        window = application.base.win
        half_width = (window.getXSize() / UI_REFERENCE_HEIGHT) / 2
        half_height = (window.getYSize() / UI_REFERENCE_HEIGHT) / 2
        camera.ui_lens.set_film_size(2 * half_width * camera.ui.scale_x, 2 * half_height * camera.ui.scale_y)
        self.top_right.position, self.bottom_left.position = (half_width, half_height), (-half_width, -half_height)

        now = time.perf_counter()
        self.altitude_text.text = f"Camera altitude: {camera_altitude_km:,.0f} km"
        self.fps_text.text = f"{1 / max(now - self._last_frame, 1e-6):.0f} FPS"
        self._last_frame = now
