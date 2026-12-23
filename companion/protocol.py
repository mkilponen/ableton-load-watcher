# -*- coding: utf-8 -*-
"""Load the shared protocol module from the Remote Script package."""

from __future__ import absolute_import, unicode_literals

import importlib.util
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PROTOCOL_PATH = os.path.join(_ROOT, "LoadWatcher", "protocol.py")
_SPEC = importlib.util.spec_from_file_location("loadwatcher_protocol", _PROTOCOL_PATH)
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)

DEFAULT_HOST = _MODULE.DEFAULT_HOST
DEFAULT_PORT = _MODULE.DEFAULT_PORT
PROTOCOL_VERSION = _MODULE.PROTOCOL_VERSION
SCRIPT_VERSION = _MODULE.SCRIPT_VERSION
CAPABILITIES = _MODULE.CAPABILITIES
MAX_MESSAGE_BYTES = _MODULE.MAX_MESSAGE_BYTES
LineBuffer = _MODULE.LineBuffer
decode_message = _MODULE.decode_message
encode_message = _MODULE.encode_message

__all__ = [
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "PROTOCOL_VERSION",
    "SCRIPT_VERSION",
    "CAPABILITIES",
    "MAX_MESSAGE_BYTES",
    "LineBuffer",
    "decode_message",
    "encode_message",
]
