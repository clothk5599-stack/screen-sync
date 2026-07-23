from pathlib import Path
import sys

import bpy


ADDON_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ADDON_ROOT))

import figma_screen_sync as addon


addon.register()
controller = addon.get_bridge_controller()
controller._port = 0
controller.start()
addon.mark_bridge_started()

if controller._thread is None or not controller._thread.is_alive():
    raise AssertionError("Exit reproduction did not start the bridge thread")
if addon._exit_pre_handler not in bpy.app.handlers.exit_pre:
    raise AssertionError("Exit reproduction is missing exit_pre cleanup")

print("SCREEN_SYNC_EXIT_BRIDGE_READY")
