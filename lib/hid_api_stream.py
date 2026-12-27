# Copyright 2026 OpenC3, Inc.
# All Rights Reserved.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# See LICENSE.md for more details.

# This file may also be used under the terms of a commercial license
# if purchased from OpenC3, Inc.

import time

import hid
from openc3.config.config_parser import ConfigParser
from openc3.streams.stream import Stream


# Sony controllers have no serial number over USB. Over Bluetooth it's their Bluetooth
# address, which this feature report has over USB: { product id: (report id, size) }
ADDRESS_REPORTS = {
    0x0CE6: (0x09, 20),  # DualSense
    0x0DF2: (0x09, 20),  # DualSense Edge
    0x05C4: (0x12, 16),  # DualShock 4 v1
    0x09CC: (0x12, 16),  # DualShock 4 v2
}


class HidApiStream(Stream):
    def __init__(self, vendor_id, product_id, serial_number=None, read_size=64, read_timeout=5.0, read_delay=None):
        super().__init__()
        self.vendor_id = int(vendor_id, 0) if isinstance(vendor_id, str) else int(vendor_id)
        self.product_id = int(product_id, 0) if isinstance(product_id, str) else int(product_id)
        self.serial_number = ConfigParser.handle_none(serial_number)
        self.read_size = int(read_size)
        read_timeout = ConfigParser.handle_none(read_timeout)
        if read_timeout is not None:
            self.read_timeout_ms = int(float(read_timeout) * 1000)
        else:
            self.read_timeout_ms = None
        self.read_delay = ConfigParser.handle_none(read_delay)
        if self.read_delay is not None:
            self.read_delay = float(self.read_delay)
        self.handle = None

    # Expected to return any amount of data on success, or a blank string on
    # closed/EOF, and may raise TimeoutError, or other errors
    def read(self):
        if self.read_delay is not None:
            time.sleep(self.read_delay)
        if self.read_timeout_ms is not None:
            data = self.handle.read(self.read_size, self.read_timeout_ms)
            if data is None or len(data) <= 0:
                raise TimeoutError()
            return bytes(data)
        else:
            data = self.handle.read(self.read_size)
            if data:
                return bytes(data)
            else:
                return b""

    # Expected to always return immediately with data if available or an empty string.
    # Should not raise errors
    def read_nonblock(self):
        if self.read_delay is not None:
            time.sleep(self.read_delay)
        data = self.handle.read(self.read_size, 0)
        if data:
            return bytes(data)
        else:
            return b""

    # Expected to write complete set of data.  May raise TimeoutError
    # or other errors.
    #
    # data [bytes] Binary data to write to the stream
    def write(self, data):
        # Only a negative result is an error. Windows pads the data to the device's longest
        # report, so a successful write can return more than len(data)
        if self.handle.write(data) < 0:
            raise RuntimeError(f"HIDAPI write failed: {self.handle.error()}")

    # Reads a HID feature report. Returns the report bytes including the report id.
    #
    # report_id [int] Feature report id to request
    # size [int] Maximum report size including the report id byte
    def get_feature_report(self, report_id, size):
        return bytes(self.handle.get_feature_report(report_id, size))

    # Connects the stream
    def connect(self):
        path = self._find_path()
        if path is None:
            raise RuntimeError(f"HIDAPI Device {self.vendor_id}:{self.product_id}:{self.serial_number} Not Found")
        self.handle = hid.device()
        try:
            self.handle.open_path(path)
        except (IOError, OSError) as error:
            self.handle = None
            raise RuntimeError(
                f"Failed to Open HIDAPI Device {self.vendor_id}:{self.product_id}:{self.serial_number}"
            ) from error

    # The path of the device to open, or None. The first one if there's no serial number to
    # look for. Devices are only opened to ask for their address if none has the serial number.
    def _find_path(self):
        devices = hid.enumerate(self.vendor_id, self.product_id)
        for device in devices:
            if not self.serial_number or device["serial_number"] == self.serial_number:
                return device["path"]
        if not self.serial_number:
            return None
        wanted = self.serial_number.replace(":", "").replace("-", "").upper()
        for device in devices:
            if not device["serial_number"] and self._read_address(device["path"]) == wanted:
                return device["path"]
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

    # Returns True if connected or False otherwise
    def connected(self):
        if self.handle:
            return True
        else:
            return False

    # Disconnects the stream
    # Note that streams are not designed to be reconnected and must be recreated
    def disconnect(self):
        if self.connected():
            self.handle.close()
            self.handle = None
