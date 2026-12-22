# MIT License

# Copyright (c) 2026 Matteo Pignataro
# Copyright (c) 2026 PoliMOVE Autonomous Racing Team

# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:

# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.

# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

from enum import Enum
from pathlib import Path
from decimal import Decimal
import re

import sys
import hashlib


def cppLicenseComment() -> str:
    license_text = Path(__file__).resolve().with_name(
        "LICENSE").read_text(encoding="utf-8")
    return "\n".join("// " + line if line else "//" for line in license_text.splitlines()) + "\n\n"


class Color(Enum):
    BLACK = 30
    RED = 31
    GREEN = 32
    YELLOW = 33
    BLUE = 34
    MAGENTA = 35
    CYAN = 36
    WHITE = 37
    DEFAULT = 39


def print_colored(text: str, color: Color = Color.DEFAULT, bold: bool = False) -> None:
    bold_code = "1;" if bold else ""
    print(f"\033[{bold_code}{color.value}m{text}\033[0m", file=sys.stderr)


def parseMsgFields(dbc_file, dbc: dict):
    current_msg_name = None
    msg_length = 0

    # Parse the messages IDs and fields
    for line in dbc_file:
        split = line.strip().split(" ")
        if len(line) > 3:
            # If line starts with BO_ it means we have a message declaration
            if split[0] == "BO_":
                # Gather message info
                msg_id = int(split[1])
                # Remove the : at the end of the name
                msg_name = str(split[2][0:-1])
                msg_length = int(split[3])
                msg_sender = str(split[4])

                # Add the message if not already present
                if msg_name in dbc.keys():
                    print_colored("[Parser] Duplicated message: " +
                                  msg_name + ", skipping", Color.YELLOW, True)
                    continue

                # Add the struct only if the length is valid
                if msg_length <= 0:
                    print_colored(
                        f"[Parser] Message {msg_name} has length 0, skipping!", Color.YELLOW, True)
                    continue

                dbc[msg_name] = {}
                # Remove eventual extended can frame bits (29 bits at max)
                dbc[msg_name]["id"] = msg_id & 0x1FFFFFFF
                dbc[msg_name]["unmasked_id"] = msg_id
                dbc[msg_name]["is_extended"] = dbc[msg_name]["id"] != msg_id
                dbc[msg_name]["length"] = msg_length
                dbc[msg_name]["sender"] = msg_sender
                dbc[msg_name]["fields"] = {}
                dbc[msg_name]["multiplexor"] = None
                dbc[msg_name]["value_tables"] = {}

                # Set the new message flag and set the msg_name
                current_msg_name = msg_name

            # If line starts with SG_ it means we have a message field
            elif split[0] == "SG_" and current_msg_name is not None:
                # Check if there is multiplexing
                multiplex_signal = 1 if split[2] != ":" else 0
                multiplexor_signal = 1 if multiplex_signal > 0 and split[2] == "M" else 0

                # If the message already has a multiplexor, skip the message (bad dbc file)
                if multiplexor_signal and dbc[current_msg_name]["multiplexor"] != None:
                    print_colored("[Parser] Multiple multiplexor signals in the same message: " +
                                  current_msg_name + ", skipping entire message", Color.YELLOW, True)
                    # Remove the message from the dbc dictionary
                    del dbc[current_msg_name]
                    current_msg_name = None
                    continue

                if multiplexor_signal:
                    # Add the signal as message multiplexor
                    dbc[current_msg_name]["multiplexor"] = split[1]

                # If extended multiplexing no support
                if (split[2].find("M") != -1) and (split[2] != "M"):
                    print_colored("[Parser] Extended multiplexing: " + current_msg_name +
                                  ", skipping entire message", Color.YELLOW, True)
                    # Remove the message from the dbc dictionary
                    del dbc[current_msg_name]
                    current_msg_name = None
                    continue

                # Gather the field info
                field_name = split[1]
                field = {}
                field["is_multiplexor"] = multiplexor_signal
                field["multiplex_value"] = int(split[2].replace(
                    "m", "")) if multiplex_signal and (not multiplexor_signal) else None
                field["start_bit"] = int(
                    split[3 + multiplex_signal].split("|")[0])
                field["length"] = int(
                    split[3 + multiplex_signal].split("|")[1].split("@")[0])
                # If 1 little-endian (Intel), If 0 big endian
                field["endianness"] = int(
                    split[3 + multiplex_signal].split("@")[1][0])
                field["sign"] = split[3 + multiplex_signal][-1]
                field["scale"] = float(
                    split[4 + multiplex_signal].replace("(", "").replace(")", "").split(",")[0])
                field["offset"] = float(
                    split[4 + multiplex_signal].replace("(", "").replace(")", "").split(",")[1])
                field["min"] = float(
                    split[5 + multiplex_signal].replace("[", "").replace("]", "").split("|")[0])
                field["max"] = float(
                    split[5 + multiplex_signal].replace("[", "").replace("]", "").split("|")[1])
                field["unit"] = split[6 + multiplex_signal].replace('"', "")
                field["receiver"] = split[7 + multiplex_signal]
                field["float_size"] = 0

                # Check if float by using decimals to compare exactly the rounded number with the original one
                scale_decimal = Decimal(
                    split[4 + multiplex_signal].replace("(", "").replace(")", "").split(",")[0].lower())
                offset_decimal = Decimal(
                    split[4 + multiplex_signal].replace("(", "").replace(")", "").split(",")[1].lower())
                is_float = scale_decimal != scale_decimal.to_integral_value(
                ) or offset_decimal != offset_decimal.to_integral_value()

                field["is_float"] = is_float

                # If big endian, correct the start_bit reference to be more comfortable (as it should be!). This
                # is originated by the fact that when using big endian, the start_bit is considering the actual LSB.
                # But since the bytes are inverted, the counter is not expressing the actual first bit of data that is
                # encountered but the actual bit 0. So if the bit count (big endian) goes like: 7 6 5 4 3 2 1 0, the start
                # bit references the bit 0 instead of the bit 7.
                if field["endianness"] == 0:
                    start_bit = field["start_bit"]
                    field["start_bit"] = (start_bit // 8) * \
                        8 + (8 - start_bit % 8) - 1

                if not is_float:
                    field["offset"] = int(field["offset"])
                    field["scale"] = int(field["scale"])

                if field["start_bit"] >= msg_length * 8 or field["start_bit"] < 0 or field["start_bit"] + field["length"] > msg_length * 8:
                    print_colored(
                        f"[Parser] Invalid start bit {field_name} ({current_msg_name}): {field["start_bit"]}", Color.YELLOW, True)
                    continue

                if field["endianness"] != 0 and field["endianness"] != 1:
                    print_colored(
                        f"[Parser] Invalid endianness {field_name} ({current_msg_name}): {field['endianness']}, skipping!", Color.YELLOW, True)
                    continue

                if field["length"] > 64 or field["length"] == 0:
                    print_colored(
                        f"[Parser] Invalid field length {field_name} ({current_msg_name}): {field['length']}, skipping!", Color.YELLOW, True)
                    continue

                if field["is_multiplexor"] and (round(field["scale"]) != 1 or round(field["offset"]) != 0):
                    print_colored(
                        f"[Parser] Invalid field scale/offset {field_name}: a multiplexor with custom scale/offset values is not supported, skipping!", Color.YELLOW, True)
                    continue

                # Add the parsed field into the dbc struct
                dbc[current_msg_name]["fields"][field_name] = field

            else:
                current_msg_name = None


def parseValueTables(dbc_file, dbc: dict):
    # Parse the value tables
    for line in dbc_file:
        split = line.strip().split(" ")
        # Use the " to split to include also spaces in the naming
        split_enum = line.strip().split('"')

        if split[0] == "VAL_" and len(split) > 1:
            # Gather the value table info
            msg_id = int(split[1])
            field_name = split[2]

            # The first split_enum will be VAL_ + id + field_name + first number
            split_enum[0] = split_enum[0].split(" ")[3]

            # Discard the ; at the end of the split sequence
            split_enum = split_enum[0:-1]

            if len(split_enum) % 2 == 1:
                # The VAL is wrongly populated. After the three initial fields
                # it should be composed of pairs of <number, name>
                print_colored(
                    f"[Parser] Invalid VAL instruction: {line[-1:]}, skipping!", Color.YELLOW, True)
                print(split_enum)
                continue

            # For every pair extract number and field name
            values_dict = {}
            for i in range((len(split_enum)) // 2):
                number = int(split_enum[2*i].strip())
                # Convert every non alphanumerical char to _
                name = "State_" + \
                    re.sub('[^0-9a-zA-Z]+', '_',
                           (split_enum[2*i + 1]).replace(' ', "_"))
                values_dict[name] = number

            # Look inside the parsed dbc to find the entry with the same id
            for i in dbc:
                msg = dbc[i]
                if msg["unmasked_id"] == msg_id:
                    # Check that the field is not float
                    if msg["fields"][field_name]["is_float"]:
                        break

                    # Check that the field has trivial scaling + offset values.
                    # Non trivial scale + offset are not supported since the output struct is forcefully int64_t
                    if abs(msg["fields"][field_name]["offset"]) >= 1e-5 or abs(msg["fields"][field_name]["scale"] - 1) >= 1e-5:
                        break

                    # Add the value table to the message
                    msg["value_tables"][field_name] = values_dict
                    break


def parseFloatValues(dbc_file, dbc: dict):
    # Parse declared float encoded values
    for line in dbc_file:
        split = line.strip().split(" ")

        # Detected a float/double explicit declaration
        if split[0] == "SIG_VALTYPE_" and len(split) > 1:
            msg_id = int(split[1].strip())
            field_name = split[2].strip()

            float_num = int(split[4].strip().split(";")[0])
            float_size = 0

            # Determine the float size
            if float_num == 1:
                float_size = 32
            elif float_num == 2:
                float_size = 64
            else:
                print_colored(
                    f"[Parser] Invalid SIG_VALTYPE float: {line}!", Color.YELLOW, True)
                continue

            # Assign the float size to the specific field
            for i in dbc:
                msg = dbc[i]
                if msg["unmasked_id"] == msg_id:
                    # Check if the field length is compatible with the float size
                    if msg["fields"][field_name]["length"] != float_size:
                        print_colored(
                            f"[Parser] Length mismatch between float field {field_name} and {line}!", Color.YELLOW, True)
                        break

                    msg["fields"][field_name]["float_size"] = float_size
                    msg["fields"][field_name]["is_float"] = True
                    break


def ComputeSha256(filepath):
    """Computes the SHA256 hash of a file given its path."""
    with open(filepath, 'rb') as f:
        # Uses Python 3.11+ file_digest if available, with a fallback for older versions
        if hasattr(hashlib, 'file_digest'):
            return hashlib.file_digest(f, 'sha256').hexdigest()

        hasher = hashlib.sha256()
        while chunk := f.read(65536):
            hasher.update(chunk)
        return hasher.hexdigest()
