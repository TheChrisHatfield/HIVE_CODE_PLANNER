"""Tests for the antialiased HIVE Voice bot art (launcher/voice_art.py)."""

from __future__ import annotations

import pytest

from hive_planner.launcher import voice_art
from hive_planner.launcher.theme import COLORS

pytestmark = pytest.mark.skipif(not voice_art.AVAILABLE, reason="Pillow not installed")


def test_high_res_export_is_scale_times_on_screen_size() -> None:
    assert voice_art.mic_image(False, out_scale=4).size == (224, 224)
    assert voice_art.hangup_image(out_scale=4).size == (136, 136)
    assert voice_art.mute_image(False, out_scale=4).size == (136, 136)
    assert voice_art.mute_image(True).size == (voice_art.HANGUP_SIZE, voice_art.HANGUP_SIZE)
    assert voice_art.side_image(out_scale=4).size == (136, 136)
    assert voice_art.orb_image(True, 0.0, 150, out_scale=4).size == (600, 600)


def test_on_screen_size_is_logical_size() -> None:
    assert voice_art.mic_image(False).size == (voice_art.MIC_SIZE, voice_art.MIC_SIZE)
    assert voice_art.orb_image(False, 1.3, 150).size == (150, 150)


def test_orb_background_is_transparent_at_the_corners() -> None:
    img = voice_art.orb_image(False, 0.5, 150)
    assert img.getpixel((0, 0))[3] == 0
    assert img.getpixel((149, 149))[3] == 0


def test_orb_frames_change_with_phase() -> None:
    a = voice_art.orb_image(False, 0.0, 150).tobytes()
    b = voice_art.orb_image(False, 1.0, 150).tobytes()
    assert a != b


def test_blob_points_is_closed_ring_with_requested_steps() -> None:
    pts = voice_art.blob_points(50, 50, 20, 0.0, 0.05, steps=64)
    assert len(pts) == 128
    assert all(isinstance(v, float) for v in pts)



# --- speaking indicator: model speech widens the wobble, user speech tints the accent ---


def test_model_level_widens_the_wobble_and_user_level_adds_some() -> None:
    idle = voice_art.orb_amp(False)
    assert voice_art.orb_amp(False, model_level=1.0) > idle
    assert voice_art.orb_amp(False, user_level=1.0) > idle
    assert voice_art.orb_amp(False, model_level=1.0) > voice_art.orb_amp(False, user_level=1.0)
    # Levels are clamped, so a runaway meter cannot blow the orb up.
    assert voice_art.orb_amp(False, model_level=9.0) == voice_art.orb_amp(False, model_level=1.0)


def test_loud_model_changes_the_orb_frame() -> None:
    idle = voice_art.orb_image(False, 0.4, 150).tobytes()
    talking = voice_art.orb_image(False, 0.4, 150, model_level=1.0).tobytes()
    assert idle != talking


def test_user_speaking_tints_the_accent_layer_blue() -> None:
    # (35, 67) sits inside the accent layer and outside the two layers drawn over it.
    probe = (35, 67)
    model = voice_art.orb_image(False, 0.0, 150, model_level=1.0).convert("RGBA")
    user = voice_art.orb_image(False, 0.0, 150, user_level=1.0).convert("RGBA")
    idle = voice_art.orb_image(False, 0.0, 150).convert("RGBA")
    assert idle.getpixel(probe)[:3] == _rgb(COLORS["primary_light"])
    assert model.getpixel(probe)[:3] == _rgb(COLORS["primary_light"])
    assert user.getpixel(probe)[:3] == _rgb(voice_art.USER_SPEAKING_TINT)


def test_louder_model_keeps_the_green_accent_even_with_some_mic() -> None:
    assert voice_art.orb_accent(0.9, 0.2) == COLORS["primary_light"]
    assert voice_art.orb_accent(0.1, 0.6) == voice_art.USER_SPEAKING_TINT
    assert voice_art.orb_accent(0.0, 0.0) == COLORS["primary_light"]


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
