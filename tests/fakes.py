# -*- coding: utf-8 -*-
"""Tiny stand-ins for Live Object Model objects."""

from __future__ import absolute_import, unicode_literals


class Obj(object):
    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)


def audio_clip(name, path, length, sample_rate=44100.0):
    return Obj(
        name=name,
        is_audio_clip=True,
        is_midi_clip=False,
        file_path=path,
        sample_length=length,
        sample_rate=sample_rate,
    )


def midi_clip(name):
    return Obj(
        name=name,
        is_audio_clip=False,
        is_midi_clip=True,
        file_path="",
        sample_length=-1,
        sample_rate=0.0,
    )


def slot(clip=None):
    return Obj(has_clip=clip is not None, clip=clip)


def simpler(path, length, name="Simpler"):
    sample = None
    if path or length > 0:
        sample = Obj(file_path=path, length=length, sample_rate=44100)
    return Obj(
        name=name,
        class_name="OriginalSimpler",
        sample=sample,
        can_have_chains=False,
        can_have_drum_pads=False,
        has_drum_pads=False,
    )


def rack(name, chains=None, pads=None, returns=None):
    return Obj(
        name=name,
        class_name="DrumGroupDevice" if pads else "InstrumentGroupDevice",
        can_have_chains=True,
        can_have_drum_pads=bool(pads),
        has_drum_pads=bool(pads),
        chains=chains or [],
        return_chains=returns or [],
        drum_pads=pads or [],
        sample=None,
    )


def track(name, slots=None, arrangement=None, devices=None, frozen=False, takes=None):
    return Obj(
        name=name,
        clip_slots=slots or [],
        arrangement_clips=arrangement or [],
        devices=devices or [],
        is_frozen=frozen,
        take_lanes=takes or [],
    )


class FakeApp(object):
    current_dialog_message = ""
    open_dialog_count = 0

    def get_version_string(self):
        return "12.1.5"
