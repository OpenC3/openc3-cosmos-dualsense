# Copyright 2026 OpenC3, Inc.
# All Rights Reserved.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# See LICENSE.md for more details.

# This file may also be used under the terms of a commercial license
# if purchased from OpenC3, Inc.

import zlib

from openc3.utilities.logger import Logger

from dualsense_protocol import DualsenseProtocol


# Handles the DualShock 4 USB and Bluetooth report formats. Intended to be used as a
# BRIDGE_PROTOCOL on a DualsenseInterface so it runs next to the device where each
# read returns exactly one HID report.
#
# Reads:
#   * USB input report 0x01 (64 bytes) and Bluetooth input report 0x11 (78 bytes) are
#     normalized to one 70 byte STATE report with report id 0x11
#   * Bluetooth simple input report 0x01 (10 bytes) is passed through as BTSTATE
#   * Feature reports requested by commands are returned as their own packets, with
#     Bluetooth versions validated and normalized to the USB layout
#   * Anything else is dropped so the byte stream to COSMOS stays framed
#
# Writes:
#   * Output report 0x05 (32 bytes) is sent as is over USB or wrapped in output
#     report 0x11 with header and CRC32 over Bluetooth
#   * A single feature report id byte (0x02, 0x12, 0xA3) requests that feature report
class Dualshock4Protocol(DualsenseProtocol):
    BT_INPUT_REPORT_ID = 0x11
    STATE_REPORT_ID = 0x11
    # Common data + touch report count + 4 touch reports + 1 byte of padding to match the
    # STATE packet's defined length
    STATE_REPORT_SIZE = 71
    USB_COMMON_OFFSET = 1
    USB_TOUCH_END = 61
    BT_COMMON_OFFSET = 3
    BT_TOUCH_END = 72

    USB_OUTPUT_REPORT_ID = 0x05
    USB_OUTPUT_REPORT_SIZE = 32
    BT_OUTPUT_REPORT_ID = 0x11
    # HID + CRC32 flags
    BT_OUTPUT_HW_CONTROL = 0xC0

    CALIBRATION_REPORT_ID = 0x02
    # Normalized (USB) feature report sizes keyed by the id used in commands and telemetry
    FEATURE_REPORT_SIZES = {CALIBRATION_REPORT_ID: 37, 0x12: 16, 0xA3: 49}
    # Bluetooth report id and size (including CRC32) where it differs from USB
    BT_FEATURE_REPORTS = {CALIBRATION_REPORT_ID: (0x05, 41), 0xA3: (0xA3, 53)}
    FEATURE_CRC_SEED = b"\xa3"

    def read_data(self, data, extra=None):
        if len(data) <= 0:
            return super().read_data(data, extra)

        report_id = data[0]
        if report_id == self.USB_INPUT_REPORT_ID and len(data) >= self.USB_INPUT_REPORT_SIZE:
            self.bluetooth = False
            report = bytes([self.STATE_REPORT_ID]) + bytes(data[self.USB_COMMON_OFFSET : self.USB_TOUCH_END])
            return (report.ljust(self.STATE_REPORT_SIZE, b"\x00"), extra)

        if report_id == self.BT_INPUT_REPORT_ID and len(data) >= self.BT_INPUT_REPORT_SIZE:
            self.bluetooth = True
            crc_offset = self.BT_INPUT_REPORT_SIZE - 4
            crc = zlib.crc32(self.INPUT_CRC_SEED + bytes(data[:crc_offset]))
            if crc != int.from_bytes(data[crc_offset : self.BT_INPUT_REPORT_SIZE], "little"):
                return ("STOP", extra)
            # Bluetooth adds two header bytes after the report id
            report = bytes([self.STATE_REPORT_ID]) + bytes(data[self.BT_COMMON_OFFSET : self.BT_TOUCH_END])
            return (report.ljust(self.STATE_REPORT_SIZE, b"\x00"), extra)

        # USB is handled above so this is only the Bluetooth simple report
        return super().read_data(data, extra)

    def write_output_report(self, report):
        if self.bluetooth:
            bt_report = bytearray(self.BT_OUTPUT_REPORT_SIZE)
            bt_report[0] = self.BT_OUTPUT_REPORT_ID
            bt_report[1] = self.BT_OUTPUT_HW_CONTROL
            bt_report[3 : 3 + self.USB_OUTPUT_REPORT_SIZE - 1] = report[1:]
            crc_offset = self.BT_OUTPUT_REPORT_SIZE - 4
            crc = zlib.crc32(self.OUTPUT_CRC_SEED + bytes(bt_report[:crc_offset]))
            bt_report[crc_offset:] = crc.to_bytes(4, "little")
            self.interface.write_interface(bytes(bt_report))
        else:
            self.interface.write_interface(bytes(report))

    def request_feature_report(self, report_id):
        if not self.bluetooth or report_id not in self.BT_FEATURE_REPORTS:
            return super().request_feature_report(report_id)

        bt_report_id, bt_size = self.BT_FEATURE_REPORTS[report_id]
        try:
            report = self.interface.stream.get_feature_report(bt_report_id, bt_size)
        except Exception as error:
            Logger.error(f"{self.interface.name}: Failed to get feature report 0x{bt_report_id:02X}: {error}")
            return False
        crc_offset = bt_size - 4
        if (
            len(report) < bt_size
            or report[0] != bt_report_id
            or zlib.crc32(self.FEATURE_CRC_SEED + report[:crc_offset])
            != int.from_bytes(report[crc_offset:bt_size], "little")
        ):
            Logger.error(f"{self.interface.name}: Invalid feature report 0x{bt_report_id:02X} received")
            return False

        size = self.FEATURE_REPORT_SIZES[report_id]
        normalized = bytearray(report[:size])
        normalized[0] = report_id
        if report_id == self.CALIBRATION_REPORT_ID:
            # Bluetooth orders the gyro limits as all the plus values then all the minus
            # values (pitch, yaw, roll) where USB alternates plus and minus per axis
            plus = report[7:13]
            minus = report[13:19]
            for axis in range(3):
                normalized[7 + axis * 4 : 9 + axis * 4] = plus[axis * 2 : axis * 2 + 2]
                normalized[9 + axis * 4 : 11 + axis * 4] = minus[axis * 2 : axis * 2 + 2]
        self.feature_reports.append(bytes(normalized))
        return True
