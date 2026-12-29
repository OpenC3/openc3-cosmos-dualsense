# Copyright 2026 OpenC3, Inc.
# All Rights Reserved.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# See LICENSE.md for more details.

# This file may also be used under the terms of a commercial license
# if purchased from OpenC3, Inc.

import hid
from openc3.streams.hid_stream import HidStream


# Sony controllers have no serial number over USB. Over Bluetooth it's their Bluetooth
# address, which this feature report has over USB: { product id: (report id, size) }
ADDRESS_REPORTS = {
    0x0CE6: (0x09, 20),  # DualSense
    0x0DF2: (0x09, 20),  # DualSense Edge
    0x05C4: (0x12, 16),  # DualShock 4 v1
    0x09CC: (0x12, 16),  # DualShock 4 v2
}


class DualsenseStream(HidStream):
    # Devices are only opened to ask for their address if none has the serial number
    def find_device(self, devices):
        device = super().find_device(devices)
        if device is not None or not self.serial_number:
            return device
        wanted = self.serial_number.replace(":", "").replace("-", "").upper()
        for device in devices:
            if not device["serial_number"] and self._read_address(device["path"]) == wanted:
                return device
        return None

    # The Bluetooth address of a controller connected over USB, such as 4CB99BD894D4, or None
    def _read_address(self, path):
        if self.product_id not in ADDRESS_REPORTS:
            return None
        report_id, size = ADDRESS_REPORTS[self.product_id]
        handle = hid.device()
        try:
            handle.open_path(path)
            report = bytes(handle.get_feature_report(report_id, size))
        except OSError:
            # Used by another program, or unplugged. It could still be another controller.
            return None
        finally:
            handle.close()
        # After the report id, last byte first
        return report[6:0:-1].hex().upper() if len(report) >= 7 else None
