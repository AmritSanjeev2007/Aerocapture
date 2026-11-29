# pyright: standard

""" The 3D scene, made of ordinary Ursina entities: Titan, Saturn and its rings, the starfield, the Sun, the
trajectory, the circularising burn's arrow and the axes gizmo.

The Sun, Titan and Saturn never move, so all their lighting (and the shadows Saturn and its rings cast on each
other) is baked into their maps (``assets/``), and every entity is drawn unlit. Titan and Saturn are spheres, as
in the calculations. Their meshes are assets too: ``body.bam`` (a unit sphere) and ``saturn_rings.bam``.

Ursina's world frame is left-handed, like the calculations' frame (see ``CALC_TO_DISPLAY``), so it *is* the
calculations' frame (in km): the trajectory is drawn as it's calculated. The maps were baked, and the meshes made,
in the display frame below, and the meshes were then mirrored into Ursina's frame by ``CALC_TO_DISPLAY``.

Display frame (units are km):
    + Titan sits at the origin.
    + ``+y`` is the north pole of both Titan and Saturn (Titan orbits almost exactly in Saturn's equatorial plane).
    + Saturn lies in the ``x-z`` plane, ``TITAN_ORBIT_RADIUS_KM`` away from Titan.
    + Titan is tidally locked, so the centre of its map (longitude 0) always faces Saturn. """

import numpy as np
from panda3d.core import TransparencyAttrib
from ursina import EditorCamera, Entity, Mesh, Text, Texture, Vec3, camera, clamp, color, load_model, scene

from .constants import *

SATURN_POSITION = SATURN_DIRECTION * TITAN_ORBIT_RADIUS_KM


def _texture(path) -> Texture:
    return Texture(path, filtering="mipmap")


def _model(name: str):
    return load_model(name, folder=ASSETS_PATH)  # Panda3D makes a new copy each time.


def _lines(entity: Entity, points: np.ndarray, colors: np.ndarray) -> None:
    """ Replaces the ``entity``'s model by one line through the ``points`` (km), with an RGB colour per point. """
    entity.model = None if len(points) < 2 else Mesh(
        vertices=points.tolist(), colors=np.c_[colors, np.ones(len(points))].tolist(), mode="line",
        thickness=TRAJECTORY_WIDTH)


class Scene:
    def __init__(self, ui_corner: Entity) -> None:
        """ The axes gizmo is placed relative to ``ui_corner``, the bottom left corner of the UI. """
        # The starfield and the Sun follow the camera and are drawn first, behind everything else.
        self.sky = Entity(model=_model("body"), texture=_texture(STARMAP_TEXTURE_PATH), scale=SKY_RADIUS_KM,
                          double_sided=True)
        sun = Entity(parent=self.sky, model="quad", texture=_texture(SUN_TEXTURE_PATH), double_sided=True,
                     position=tuple(CALC_TO_DISPLAY @ SUN_DIRECTION * 0.9), scale=0.9 * SUN_GLARE_WIDTH)
        sun.look_at(self.sky)  # Faces the camera, which is always at the sky's centre.
        for i, entity in enumerate((self.sky, sun)):
            entity.setBin("background", i)
            entity.setDepthWrite(False)

        # Turned by 90 degrees so the centre of Titan's map faces Saturn (along +z).
        self.titan = Entity(model=_model("body"), texture=_texture(TITAN_TEXTURE_PATH), scale=TITAN_RADIUS_KM,
                            rotation_y=90, double_sided=True)
        self.saturn = Entity(position=tuple(CALC_TO_DISPLAY @ SATURN_POSITION))
        Entity(parent=self.saturn, model=_model("body"), texture=_texture(SATURN_TEXTURE_PATH),
               scale=SATURN_RADIUS_KM, double_sided=True)
        rings = Entity(parent=self.saturn, model=_model("saturn_rings"), texture=_texture(RINGS_TEXTURE_PATH),
                       double_sided=True)
        rings.setTransparency(TransparencyAttrib.M_alpha)

        self.trajectory, self.burn = Entity(), Entity()

        # The gizmo shows the calculations' (i.e. the world's) axes, turned like the camera sees them.
        self.axes = Entity(parent=ui_corner, position=AXES_GIZMO_POSITION, scale=AXES_GIZMO_LENGTH)
        self.axis_labels = []
        for axis, rgb, name in zip(np.eye(3), AXIS_COLORS, "xyz"):
            axis_color = color.rgb(*rgb)
            Entity(parent=self.axes, model=Mesh(vertices=[(0, 0, 0), tuple(axis)], mode="line", thickness=3),
                   color=axis_color)
            self.axis_labels.append(Text(name, parent=self.axes.parent, origin=(0, 0), color=axis_color, scale=0.8))

        # Ursina's orbiting camera: hold the right mouse button to orbit, the middle one to pan, and scroll to zoom.
        # It starts slightly above the ring plane and looks at Titan with Saturn off to the side.
        camera.clip_plane_far = 2.0 * SKY_RADIUS_KM
        camera.position = (0, 0, -4.0 * TITAN_RADIUS_KM)
        self.camera = EditorCamera(rotation=(10, 20, 0), pan_speed=(1, 1))

    @property
    def camera_altitude_km(self) -> float:
        return camera.world_position.length() - TITAN_RADIUS_KM

    def recentre(self) -> None:
        self.camera.position = (0, 0, 0)

    def set_trajectory(self, positions_m: np.ndarray, times: np.ndarray) -> None:
        """ Draws the line through the (N, 3) ``positions_m`` (calculations' frame), coloured by their ``times``. """
        stride = max(1, len(times) // TRAJECTORY_MAX_DRAWN_POINTS)
        positions, times = positions_m[::stride] / 1000.0, times[::stride]
        progress = ((times - times[0]) / max(times[-1] - times[0], 1e-6) if len(times) else times)[:, None]
        _lines(self.trajectory, positions, (1 - progress) * TRAJECTORY_START_COLOR + progress * TRAJECTORY_END_COLOR)

    def set_burn(self, burn) -> None:
        """ Draws an arrow along the thrust of a burn (``circular_burn.ApoapsisBurn``) from where it happens, or nothing
        for ``None``. Its length is fixed (``BURN_ARROW_LENGTH_KM``) so it's visible from afar. """
        if burn is None:
            _lines(self.burn, np.zeros((0, 3)), np.zeros((0, 3)))
            return
        base = np.asarray(burn.position) / 1000.0
        direction = np.asarray(burn.delta_v) / np.linalg.norm(burn.delta_v)
        tip = base + BURN_ARROW_LENGTH_KM * direction
        side = np.cross(direction, [0.0, 1.0, 0.0])
        side = side / np.linalg.norm(side) if np.linalg.norm(side) > 1e-6 else np.array([1.0, 0.0, 0.0])
        up = np.cross(side, direction)
        head = [tip - 0.2 * BURN_ARROW_LENGTH_KM * direction + 0.07 * BURN_ARROW_LENGTH_KM * offset
                for offset in (side, -side, up, -up)]
        points = np.array([base, tip] + [p for corner in head for p in (corner, tip)])  # the head's lines retrace
        _lines(self.burn, points, np.tile(BURN_ARROW_COLOR, (len(points), 1)))

    def update(self) -> None:
        """ Called every frame. """
        self.sky.position = camera.world_position
        camera.perspective_lens.setMinFov(FIELD_OF_VIEW_DEG)  # Ursina's fov is the horizontal one.
        # The near plane is pushed out as far as it can go, so the depth buffer can still tell Saturn from its rings.
        to_saturn = np.linalg.norm(np.subtract(camera.world_position, CALC_TO_DISPLAY @ SATURN_POSITION))
        camera.clip_plane_near = max(10.0, 0.5 * min(self.camera_altitude_km, to_saturn - RINGS_OUTER_RADIUS_KM))
        self.camera.target_z = clamp(self.camera.target_z, -2.0 * TITAN_ORBIT_RADIUS_KM, -(TITAN_RADIUS_KM + 20.0))

        to_view = camera.getQuat(scene).conjugate()  # world -> camera
        self.axes.setQuat(to_view)
        for axis, label in zip(np.eye(3), self.axis_labels):
            tip = to_view.xform(Vec3(*axis)) * AXES_GIZMO_LENGTH * 1.3
            label.position = (AXES_GIZMO_POSITION[0] + tip[0], AXES_GIZMO_POSITION[1] + tip[1], -1)
