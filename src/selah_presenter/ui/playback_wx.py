"""Adaptador wx para el núcleo de reproducción independiente."""

from __future__ import annotations

import wx

from ..playback import PlaybackController, PlaybackHost
from ..player import MPVAudio, MPVVideo, can_embed


class WxTimer:
    """Implementa ``TimerPort`` con un timer de wx."""

    def __init__(self, frame: wx.Frame, callback: object) -> None:
        self._timer = wx.Timer(frame)
        frame.Bind(wx.EVT_TIMER, callback, self._timer)

    def start(self, interval_ms: int) -> None:
        self._timer.Start(interval_ms)

    def stop(self) -> None:
        self._timer.Stop()


def create_playback_controller(
    host: PlaybackHost,
    frame: wx.Frame,
) -> PlaybackController:
    return PlaybackController(
        host,
        audio=MPVAudio(),
        video_factory=lambda wid: MPVVideo(wid=wid),
        can_embed=can_embed,
        schedule=wx.CallAfter,
        timer_factory=lambda callback: WxTimer(frame, callback),
        display_count=lambda: wx.Display.GetCount(),
    )
