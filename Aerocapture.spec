# -*- mode: python ; coding: utf-8 -*-

# Builds a single Aerocapture.exe with the textures and shaders bundled in. Run from the repository's root:
#
#     pyinstaller Aerocapture.spec
#
# The result is written to dist/Aerocapture.exe.

from PyInstaller.utils.hooks import collect_all

# Ursina's fonts and models, and Panda3D's graphics plugin (libpandagl) and config, which are loaded at run time.
# Numba and llvmlite (which compile the calculations) are found by PyInstaller's own hooks.
ursina_datas, ursina_binaries, ursina_imports = collect_all("ursina")
panda_datas, panda_binaries, panda_imports = collect_all("panda3d")

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=ursina_binaries + panda_binaries,
    datas=[
        ("assets", "assets"),
        ("calc/titan_height_density.csv", "calc"),
        ("display/shaders", "display/shaders"),
    ]
          + ursina_datas + panda_datas,
    hiddenimports=ursina_imports + panda_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pyvista", "vtk", "matplotlib"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Aerocapture",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # Compressing the large OpenCV and numpy libraries would make every launch slower.
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # Set to True to see printed messages and errors in a terminal.
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
