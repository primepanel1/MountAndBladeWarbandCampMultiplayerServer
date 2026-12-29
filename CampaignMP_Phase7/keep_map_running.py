"""This helper is DISABLED.

Posting WM_ACTIVATE to Warband windows made the game flicker/close and
stopped HTTP polls. Vanilla still pauses the unfocused campaign map;
Module System cannot turn that off.

Close this window. Use only controller.py, then Remote Player A5 / B5.
Do not click this console while testing.
"""
from __future__ import print_function

import sys

print("keep_map_running is DISABLED.")
print("Close this window. It was interfering with Warband.")
print("Leave controller.py running. Launch Remote Player A5 and B5.")
print("Do not click console windows; that pauses the campaign.")
sys.exit(0)
