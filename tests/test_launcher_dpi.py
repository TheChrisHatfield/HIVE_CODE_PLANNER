"""DPI awareness for the launcher so Tk canvas graphics render at native resolution."""

from __future__ import annotations

import sys
from unittest import mock

from hive_planner.launcher import theme


def test_dpi_helper_is_noop_off_windows():
    with mock.patch.object(sys, "platform", "linux"):
        # Must not touch ctypes.windll (absent off Windows) and must not raise.
        theme.enable_windows_dpi_awareness()


def test_dpi_helper_requests_per_monitor_awareness_on_windows():
    fake_windll = mock.MagicMock()
    with mock.patch.object(sys, "platform", "win32"), mock.patch("ctypes.windll", fake_windll, create=True):
        theme.enable_windows_dpi_awareness()
    fake_windll.shcore.SetProcessDpiAwareness.assert_called_once_with(2)


def test_dpi_helper_falls_back_to_system_aware_when_shcore_missing():
    fake_windll = mock.MagicMock()
    fake_windll.shcore.SetProcessDpiAwareness.side_effect = OSError("old Windows")
    with mock.patch.object(sys, "platform", "win32"), mock.patch("ctypes.windll", fake_windll, create=True):
        theme.enable_windows_dpi_awareness()
    fake_windll.user32.SetProcessDPIAware.assert_called_once_with()
