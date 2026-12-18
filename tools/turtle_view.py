"""The one viewpoint the /turtles/generate pictures share.

tools/turtle_hero/render.py (the colour banner) and
tools/component_previews/render.py (the pen-and-ink part cards) both read it, so
every part on a card points the way it does on the turtle in the banner: head fin
out to the left and slightly toward the viewer, rear fin to the right.
Change it here, then re-run both scripts.
"""
CAMERA_AZIMUTH = -10     # OpenSCAD camera rot z; was 35 (head fin pointing away) until 2026-12-18
CAMERA_TILT = 62         # OpenSCAD camera rot x: 28 degrees above the horizon
SAIL_TURN = -45          # sails turned about the axle (sail_rotation_angle), or they'd be edge-on


def card_view(install_turn: float = 0) -> tuple:
    """(azimuth, elevation) for component_previews' view_matrix(). install_turn is
    the part's turn about the vertical when fitted, in Full_Turtle.scad."""
    return (install_turn - CAMERA_AZIMUTH, 90 - CAMERA_TILT)
