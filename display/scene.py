# pyright: standard

""" The 3D scene, made of ordinary Ursina entities: Titan, Saturn and its rings, the starfield, the Sun, the
trajectory, the circularising burn's arrow and the axes gizmo.

The Sun, Titan and Saturn never move, so all their lighting (and the shadows Saturn and its rings cast on each
other) is baked into their maps (``assets/``), and every entity is drawn unlit. Titan and Saturn are spheres, as
in the calculations. Their meshes are assets too: ``body.bam`` (a unit sphere) and ``saturn_rings.bam``, as are
the burn's arrow (``arrow.bam``, white, unit length along +z) and the axes gizmo (``axes.bam``, red, green and blue
arrows along +x, +y and +z).

Ursina's world frame is left-handed, like the calculations' frame (see ``CALC_TO_DISPLAY``), so it *is* the
calculations' frame (in km): the trajectory is drawn as it's calculated. The maps were baked, and the meshes made,
in the display frame below, and the meshes were then mirrored into Ursina's frame by ``CALC_TO_DISPLAY``.

Display frame (units are km):
    + Titan sits at the origin.
    + ``+y`` is the north pole of both Titan and Saturn (Titan orbits almost exactly in Saturn's equatorial plane).
    + Saturn lies in the ``x-z`` plane, ``TITAN_ORBIT_RADIUS_KM`` away from Titan.
    + Titan is tidally locked, so the centre of its map (longitude 0) always faces Saturn. """

import numpy as np
import ursina

from panda3d.core import TransparencyAttrib
from pathlib import Path
from ursina import EditorCamera, Entity, Mesh, Text, Texture, Vec3, camera, clamp, color, scene

from .constants import *
from .titan_haze import TitanHaze

SATURN_POSITION = SATURN_DIRECTION * TITAN_ORBIT_RADIUS_KM


def create_texture(path: Path) -> Texture:
    """ Creates a new texture object from the path to an image file. """
    return Texture(path, filtering="mipmap")


def load_model(name: str):
    """ Loads a 3D model from the assets folder. """
    return ursina.load_model(name, folder=ASSETS_PATH)  # Panda3D makes a new copy each time.


def create_line(entity: Entity, points: np.ndarray, colors: np.ndarray) -> None:
    """ Replaces the ``entity``'s model by one line through the ``points`` (km), with an RGB colour per point. """
    entity.model = None if len(points) < 2 else Mesh(
        vertices=points.tolist(),
        colors=np.c_[colors, np.ones(len(points))].tolist(),
        mode="line",
        thickness=TRAJECTORY_WIDTH,
    )


def create_axes_labels(ui_corner: Entity) -> list[Text]:
    """ Creates the coloured x, y, z legend below the axes gizmo. """
    x, y = AXES_GIZMO_POSITION
    return [Text(name, parent=ui_corner, color=color.rgb(*rgb), origin=(0, 0), scale=0.8,
                 position=(x + (i - 1) * 0.025, y - 0.075))
            for i, (name, rgb) in enumerate(zip("xyz", AXIS_COLORS))]


class Scene:
    def __init__(self, ui_corner: Entity) -> None:
        """ The axes gizmo is placed relative to ``ui_corner``, the bottom left corner of the UI. """
        # The starfield and the Sun follow the camera and are drawn first, behind everything else.
        self.sky = Entity(model=load_model("body"), texture=create_texture(STARMAP_TEXTURE_PATH), scale=SKY_RADIUS_KM,
                          double_sided=True)
        sun = Entity(
            parent=self.sky,
            model="quad",
            texture=create_texture(SUN_TEXTURE_PATH),
            double_sided=True,
            position=tuple(CALC_TO_DISPLAY @ SUN_DIRECTION * 0.9),  # @ is matrix multiplication
            scale=0.9 * SUN_GLARE_WIDTH,
        )
        sun.look_at(self.sky)  # Faces the camera, which is always at the sky's centre.
        for i, entity in enumerate((self.sky, sun)):
            entity.setBin("background", i)
            entity.setDepthWrite(False)

        # Turned by 90 degrees so the centre of Titan's map faces Saturn (along +z).
        self.titan = Entity(model=load_model("body"), texture=create_texture(TITAN_TEXTURE_PATH), scale=TITAN_RADIUS_KM,
                            rotation_y=90, double_sided=True)

        # Saturn is an empty entity holding the planet and its rings, so they're shown and hidden together.
        self.saturn = Entity(position=tuple(CALC_TO_DISPLAY @ SATURN_POSITION))
        Entity(parent=self.saturn, model=load_model("body"), texture=create_texture(SATURN_TEXTURE_PATH),
               scale=SATURN_RADIUS_KM, double_sided=True)
        rings = Entity(parent=self.saturn, model=load_model("saturn_rings"), texture=create_texture(RINGS_TEXTURE_PATH),
                       double_sided=True)
        rings.setTransparency(TransparencyAttrib.M_alpha)

        # Titan's haze: a shell whose shader works out how much haze each pixel looks through.
        self.haze = TitanHaze(
            model=load_model("body"),
            scale=TITAN_RADIUS_KM + HAZE_TOP_KM,
            haze_color=HAZE_COLOR,
            haze_scale_height=HAZE_SCALE_HEIGHT_KM,
            haze_density_per_km=HAZE_DENSITY_PER_KM,
            sun_dir=Vec3(*(CALC_TO_DISPLAY @ SUN_DIRECTION)),
        )

        self.trajectory = Entity()
        self.burn = Entity(model=load_model("arrow"), color=color.rgb(*BURN_ARROW_COLOR), scale=BURN_ARROW_LENGTH_KM,
                           visible=False)

        # The gizmo shows the calculations' (i.e. the world's) axes, turned like the camera sees them, with a legend
        # of their colours underneath.
        self.axes = Entity(parent=ui_corner, model=load_model("axes"), position=AXES_GIZMO_POSITION,
                           scale=AXES_GIZMO_LENGTH)
        self.axis_labels = create_axes_labels(ui_corner)

        # Ursina's orbiting camera: hold the right mouse button to orbit, the middle one to pan, and scroll to zoom.
        # It starts slightly above the ring plane and looks at Titan with Saturn off to the side.
        camera.clip_plane_far = 2.0 * SKY_RADIUS_KM
        camera.position = (0, 0, -INITIAL_CAMERA_DISTANCE_KM)
        self.camera = EditorCamera(rotation=INITIAL_CAMERA_ROTATION, pan_speed=(1, 1))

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
        create_line(self.trajectory, positions,
                    (1 - progress) * TRAJECTORY_START_COLOR + progress * TRAJECTORY_END_COLOR)

    def set_burn(self, burn) -> None:
        """ Points the arrow along the thrust of a burn (``circular_burn.ApoapsisBurn``) from where it happens, or
        hides it for ``None``. Its length is fixed (``BURN_ARROW_LENGTH_KM``) so it's visible from afar. """
        self.burn.visible = burn is not None
        if burn is not None:
            self.burn.position = Vec3(*(np.asarray(burn.position) / 1000.0))
            self.burn.look_at(self.burn.position + Vec3(*burn.delta_v))  # the arrow's +z along the thrust

    def update(self) -> None:
        """ Called every frame. """
        self.sky.position = camera.world_position
        camera.perspective_lens.setMinFov(FIELD_OF_VIEW_DEG)  # Ursina's fov is the horizontal one.
        # The near plane is pushed out as far as it can go, so the depth buffer can still tell Saturn from its rings.
        to_saturn = np.linalg.norm(np.subtract(camera.world_position, CALC_TO_DISPLAY @ SATURN_POSITION))
        camera.clip_plane_near = max(10.0, 0.5 * min(self.camera_altitude_km, to_saturn - RINGS_OUTER_RADIUS_KM))
        self.camera.target_z = clamp(self.camera.target_z, -2.0 * TITAN_ORBIT_RADIUS_KM, -(TITAN_RADIUS_KM + 20.0))

        self.haze.update_haze(self.camera_altitude_km, camera.world_position)

        # Set the rotation of the axes to follow the camera's rotation.
        self.axes.setQuat(camera.getQuat(scene).conjugate())  # world -> camera
