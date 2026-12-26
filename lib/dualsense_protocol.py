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
import zlib
from collections import deque

from openc3.config.config_parser import ConfigParser
from openc3.interfaces.protocols.protocol import Protocol
from openc3.utilities.logger import Logger


# Handles the DualSense USB and Bluetooth report formats. Intended to be used as a
# BRIDGE_PROTOCOL on a HidApiInterface so it runs next to the device where each
# read returns exactly one HID report.
#
# Reads:
#   * USB input report 0x01 (64 bytes) and Bluetooth input report 0x31 (78 bytes) are
#     normalized to one 64 byte STATE report with report id 0x31
#   * Bluetooth simple input report 0x01 (10 bytes) is passed through as BTSTATE
#   * Feature reports requested by commands are returned as their own packets
#   * Anything else is dropped so the byte stream to COSMOS stays framed
#
# Writes:
#   * Output report 0x02 (48 bytes) is sent as is over USB or wrapped in output
#     report 0x31 with sequence number and CRC32 over Bluetooth
#   * A single feature report id byte (0x05, 0x09, 0x20) requests that feature report
class DualsenseProtocol(Protocol):
    USB_INPUT_REPORT_ID = 0x01
    USB_INPUT_REPORT_SIZE = 64
    BT_SIMPLE_INPUT_REPORT_SIZE = 10
    BT_INPUT_REPORT_ID = 0x31
    BT_INPUT_REPORT_SIZE = 78
    STATE_REPORT_ID = 0x31
    STATE_REPORT_SIZE = 64

    USB_OUTPUT_REPORT_ID = 0x02
    USB_OUTPUT_REPORT_SIZE = 48
    BT_OUTPUT_REPORT_ID = 0x31
    BT_OUTPUT_REPORT_SIZE = 78
    BT_OUTPUT_TAG = 0x10

    CALIBRATION_REPORT_ID = 0x05
    FEATURE_REPORT_SIZES = {CALIBRATION_REPORT_ID: 41, 0x09: 20, 0x20: 64}

    # Seconds. A failed request can block reads, so don't retry on every simple report
    FULL_REPORTS_RETRY_DELAY = 5.0

    INPUT_CRC_SEED = b"\xa1"
    OUTPUT_CRC_SEED = b"\xa2"

    # enable_full_reports [True/False] Over Bluetooth, automatically request the
    #   calibration feature report when simple reports are seen, which switches the
    #   controller to full STATE reports
    # allow_empty_data [True/False/None] See Protocol#initialize
    def __init__(self, enable_full_reports=True, allow_empty_data=None):
        super().__init__(allow_empty_data)
        self.enable_full_reports = ConfigParser.handle_true_false(enable_full_reports)

    def reset(self):
        super().reset()
        self.bluetooth = False
        self.output_seq = 0
        self.full_reports_requested = False
        self.full_reports_retry_time = 0.0
        self.feature_reports = deque()
        self.write_buffer = b""

    def read_data(self, data, extra=None):
        if len(data) <= 0:
            if self.feature_reports:
                return (self.feature_reports.popleft(), extra)
            return super().read_data(data, extra)

        report_id = data[0]
        if report_id == self.USB_INPUT_REPORT_ID and len(data) >= self.USB_INPUT_REPORT_SIZE:
            self.bluetooth = False
            return (bytes([self.STATE_REPORT_ID]) + bytes(data[1 : self.STATE_REPORT_SIZE]), extra)

        if report_id == self.USB_INPUT_REPORT_ID and len(data) >= self.BT_SIMPLE_INPUT_REPORT_SIZE:
            self.bluetooth = True
            if (
                self.enable_full_reports
                and not self.full_reports_requested
                and time.monotonic() >= self.full_reports_retry_time
            ):
                self.full_reports_requested = self.request_feature_report(self.CALIBRATION_REPORT_ID)
                self.full_reports_retry_time = time.monotonic() + self.FULL_REPORTS_RETRY_DELAY
            return (bytes(data[: self.BT_SIMPLE_INPUT_REPORT_SIZE]), extra)

        if report_id == self.BT_INPUT_REPORT_ID and len(data) >= self.BT_INPUT_REPORT_SIZE:
            self.bluetooth = True
            crc_offset = self.BT_INPUT_REPORT_SIZE - 4
            crc = zlib.crc32(self.INPUT_CRC_SEED + bytes(data[:crc_offset]))
            if crc != int.from_bytes(data[crc_offset : self.BT_INPUT_REPORT_SIZE], "little"):
                return ("STOP", extra)
            # Bluetooth adds a sequence/tag byte after the report id
            return (bytes([self.STATE_REPORT_ID]) + bytes(data[2 : self.STATE_REPORT_SIZE + 1]), extra)

        return ("STOP", extra)

    def write_data(self, data, extra=None):
        # The bridge delivers a byte stream so split it back into reports
        data = self.write_buffer + bytes(data)
        self.write_buffer = b""
        while data:
            report_id = data[0]
            if report_id in self.FEATURE_REPORT_SIZES:
                self.request_feature_report(report_id)
                data = data[1:]
            elif report_id == self.USB_OUTPUT_REPORT_ID:
                if len(data) < self.USB_OUTPUT_REPORT_SIZE:
                    self.write_buffer = data
                    break
                self.write_output_report(data[: self.USB_OUTPUT_REPORT_SIZE])
                data = data[self.USB_OUTPUT_REPORT_SIZE :]
            else:
                # Unknown report, send it unmodified
                self.interface.write_interface(data, extra)
                break
        return ("STOP", extra)

    def write_output_report(self, report):
        if self.bluetooth:
            bt_report = bytearray(self.BT_OUTPUT_REPORT_SIZE)
            bt_report[0] = self.BT_OUTPUT_REPORT_ID
            bt_report[1] = self.output_seq << 4
            bt_report[2] = self.BT_OUTPUT_TAG
            bt_report[3 : 3 + self.USB_OUTPUT_REPORT_SIZE - 1] = report[1:]
            crc_offset = self.BT_OUTPUT_REPORT_SIZE - 4
            crc = zlib.crc32(self.OUTPUT_CRC_SEED + bytes(bt_report[:crc_offset]))
            bt_report[crc_offset:] = crc.to_bytes(4, "little")
            self.output_seq = (self.output_seq + 1) % 16
            self.interface.write_interface(bytes(bt_report))
        else:
            self.interface.write_interface(bytes(report))

    # Reads a feature report and queues it to be returned by read_data. Reports are
    # forced to their defined size so COSMOS can frame them. Returns whether it was read.
    def request_feature_report(self, report_id):
        size = self.FEATURE_REPORT_SIZES[report_id]
        try:
            report = self.interface.stream.get_feature_report(report_id, size)
        except Exception as error:
            Logger.error(f"{self.interface.name}: Failed to get feature report 0x{report_id:02X}: {error}")
            return False
        if len(report) <= 0 or report[0] != report_id:
            Logger.error(f"{self.interface.name}: Invalid feature report 0x{report_id:02X} received")
            return False
        self.feature_reports.append(report[:size].ljust(size, b"\x00"))
        return True
