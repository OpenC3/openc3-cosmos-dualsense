# Copyright 2026 OpenC3, Inc.
# All Rights Reserved.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# See LICENSE.md for more details.

# This file may also be used under the terms of a commercial license
# if purchased from OpenC3, Inc.

from openc3.interfaces.hid_interface import HidInterface

from dualsense_stream import DualsenseStream


# A HidInterface which also finds a controller by its Bluetooth address over USB
class DualsenseInterface(HidInterface):
    stream_class = DualsenseStream
