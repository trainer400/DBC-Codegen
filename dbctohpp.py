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

import argparse
import os
import subprocess
import sys
import dbcutils
from dbcutils import print_colored, Color, ComputeSha256


def parseArguments() -> dict:
    # Parse arguments from the user
    parser = argparse.ArgumentParser(
        description="Generate a C++20 header with CAN and CAN FD encoders and decoders from a DBC file.")

    parser.add_argument('in', type=str, help='Input file path (.dbc file)')
    parser.add_argument('name', type=str, help='Output class name')
    parser.add_argument(
        'out', type=str, help='Output file path (.hpp file name)')
    parser.add_argument(
        '--ros2', dest='include_ros2', action='store_true',
        help='Include ROS2 message headers and encoding methods')
    args = parser.parse_args()

    result = {}
    result["input_file"] = str(getattr(args, 'in'))
    result["class_name"] = str(getattr(args, 'name'))
    result["output_file"] = str(getattr(args, 'out'))
    result["include_ros2"] = args.include_ros2

    # Add the current working directory to the path if the path is relative
    current_working_directory = os.getcwd()

    if result["input_file"][0] != "/":
        result["input_file"] = os.path.join(
            current_working_directory, result["input_file"])

    if result["output_file"][0] != "/":
        result["output_file"] = os.path.join(
            current_working_directory, result["output_file"])

    return result


def checkArguments(args: dict):
    # Check if input file is a dbc one
    if (str(args["input_file"][-4:]).lower() != ".dbc"):
        print_colored(
            "[Input] Input file does not have a .dbc extension!", Color.RED, True)
        sys.exit(1)

    # Check that the input file exists
    if (not os.path.exists(args["input_file"])):
        print_colored("[Input] Input file does not exist!", Color.RED, True)
        sys.exit(1)


def parseDBC(args: dict):
    dbc_file = open(args["input_file"], encoding="latin-1")
    dbc = {}

    # Parse the single messages
    dbcutils.parseMsgFields(dbc_file, dbc)

    # Move to the beginning of the file
    dbc_file.seek(0)

    # Parse the value tables for enum definitions
    dbcutils.parseValueTables(dbc_file, dbc)

    # Move to the beginning of the file
    dbc_file.seek(0)

    # Parse the explicitly declared float values in the dbc file
    dbcutils.parseFloatValues(dbc_file, dbc)

    dbc_file.close()
    return dbc


def specializeDecodingFunction(code: str, msg_name: str, msg: dict, class_name: str) -> str:
    # Create the decoding templated function specialization
    if (msg["length"] > 8):
        code += f"template <> inline {class_name}::{msg_name} {class_name}::decodeFromMsg(const uint8_t * data)" + \
            "{ return fromMsgTo" + msg_name + "Fd(data);}\n"
    else:
        code += f"template <> inline {class_name}::{msg_name} {class_name}::decodeFromMsg(const uint8_t * data)" + \
            "{ return fromMsgTo" + msg_name + "(data);}\n"

    return code


def addWrappingClass(code: str, class_name: str) -> str:
    return "class " + class_name + "{\npublic:\n " \
        + "static_assert(__cplusplus >= 202002L, \"At least C++20 is required!\");\n" \
        + "static_assert(std::endian::native == std::endian::little, \"DBC parser currently requires a little-endian host\");\n" \
        + code + "\n\n};\n\n"


def addNamespace(code: str, namespace_name: str) -> str:
    return "namespace " + namespace_name + " {\n\n" + code + "\n\n}"


def addIncludes(code: str, include_ros2: bool = False) -> str:
    includes = '''#pragma once
    #include <cstdint>
    #include <stdexcept>
    #include <cmath>
    #include <cstring>
    #include <array>
    #include <optional>
    #include <map>
    #include <bit>\n'''

    # Add ros2 headers only if required
    if include_ros2:
        includes += '''#include <can_msgs/msg/frame.hpp>
    #include <can_fd_msgs/msg/can_fd_ready_frame.hpp>'''

    return includes + "\n" + code


def addEnum(code: str, msg: dict, field) -> str:
    code += f"enum class {field}Enum : int64_t " + "{\n"

    # For every state add it to the enum
    for value in msg["value_tables"][field].keys():
        code += f"{value} = {msg['value_tables'][field][value]},\n"

    code += "};\n\n"
    return code


def addStruct(code: str, msg_name: str, msg: dict) -> str:
    # Create the signature
    code += f"struct {msg_name} " + "{\n"

    # Add the message id
    code += f"static constexpr uint32_t id = {int(msg['id'])};\n"
    code += f"static constexpr uint32_t encoded_data_size = {int(msg['length'])};\n\n"

    # Add the value tables
    for f in msg["fields"]:
        if f in msg["value_tables"].keys():
            code = addEnum(code, msg, f)

    # Add the timestamp field
    code += "uint64_t rx_timestamp = 0;\n"

    # Add the struct fields
    for f in msg["fields"]:
        field = msg["fields"][f]
        field_type = ""

        # Check if enum, int or float
        if f in msg["value_tables"].keys():  # Enum
            field_type = f"{msg_name}::{f}Enum"
        elif not field["is_float"]:  # Int
            # Check int bits. Assign max length in order to cover all the possibilities
            bits = 64
            if field["length"] > 64:
                print_colored(
                    f"[Hpp] Invalid bit length {msg_name}, {field['length']}, skipping!", Color.YELLOW, True)
                continue

            # Check if bool
            if field["length"] == 1 and field["sign"] == "+" and field["scale"] == 1 and field["offset"] == 0:
                field_type = "bool"
            else:
                # Check signed
                if field["sign"] == "+" and field["scale"] > 0 and field["offset"] >= 0:
                    field_type = f"uint{bits}_t"
                else:
                    field_type = f"int{bits}_t"

        else:  # Float
            # If direct float assignment, use the exact type
            if field["float_size"] == 32:
                field_type = f"float"
            elif field["float_size"] == 64:
                field_type = f"double"
            else:
                field_type = f"double"
                if field["length"] > 64:
                    print_colored(
                        f"[Hpp] Invalid bit length {msg_name}, {field['length']}, skipping!", Color.YELLOW, True)
                    continue

        # Add the field type to the message field
        field["type"] = field_type

        if field["multiplex_value"] != None:
            field_type = f"std::optional<{field_type}>"
            code += f"{field_type} {f} = std::nullopt;\n"
        elif f in msg["value_tables"].keys():
            code += f"{field_type} {f} = static_cast<{msg_name}::{f}Enum>(0);\n"
        else:
            code += f"{field_type} {f} = 0;\n"

    # Close the struct
    code += "};\n\n"

    return code


def addConversionMethod(code: str, msg_name: str, msg: dict) -> str:
    # Create the function signature
    code += f"static inline {msg_name} fromMsgTo{msg_name}(const uint8_t * can_msg)" + "{\n"

    # Create both the little-endian data and the big-endian one
    code += f"uint64_t data = 0;\n"
    code += f"std::memcpy(&data, can_msg, {msg['length']});\n"

    code += f"uint64_t data_rev = data, data_res = 0;\n"
    code += f"float float_result_memcpy = 0;\n"
    code += f"double double_result_memcpy = 0;\n"
    code += f"swap_endian(&data_rev, sizeof(data_rev));\n\n"

    # Create the result data structure
    code += f"{msg_name} result;\n"
    code += "\n"

    fields = list(msg["fields"].keys())

    # If present, first decode the multiplexor signal
    if msg["multiplexor"] != None:
        fields.remove(msg["multiplexor"])
        fields.insert(0, msg["multiplexor"])

    for field_name in fields:
        field = msg["fields"][field_name]

        # Add guarding if statement if the current field is under multiplex
        if field["multiplex_value"] != None:
            code += f"if(static_cast<int64_t>(result.{msg['multiplexor']}) == {field['multiplex_value']})" + "{"

        # Store the to be assigned final value in this intermediate variable
        # such that if necessary the output value can be casted later
        to_be_assigned_value = ""

        # Little-endian: take the data vector, convert it to a uint64_t variable and (shift + and)
        # it to reach the desired value.
        # Big-endian: before adjusting, invert the endianness and only then (shift + and) it
        # to reach the desired value (the starting bit = total_length_bit - (field_length_bit + starting_bit)).
        # To compute the shift, consider that the bit numbering when big-endian is [7, 6, 5, 4, 3, 2, 1, 0], compared to
        # little-endian [0, 1, 2, 3, 4, 5, 6, 7].
        if field["endianness"] == 1:  # Little endian
            code += f"data_res = ((data >> {field['start_bit']}) & {2**field['length'] - 1}u);\n"
        elif field["endianness"] == 0:  # Big endian
            code += f"data_res = ((data_rev >> {64 - (field['start_bit'] + field['length'])}) & {2**field['length'] - 1}u);\n"

        # If declared float, extract the value directly by copying the data
        if field["float_size"] == 32:
            code += f"std::memcpy(&float_result_memcpy, &data_res, sizeof(float));\n"
            code += f"result.{field_name} = float_result_memcpy * {field['scale']} + {field['offset']};\n"
        elif field["float_size"] == 64:
            code += f"std::memcpy(&double_result_memcpy, &data_res, sizeof(double));\n"
            code += f"result.{field_name} = double_result_memcpy * {field['scale']} + {field['offset']};\n"
        else:
            # In case needed (if the number is expressed with two's complement), extend the sign bit when shifting
            if field["sign"] == "-":
                to_be_assigned_value = f"((std::bit_cast<int64_t>(data_res) << {64 - field['length']}) >> {64 - field['length']}) * {field['scale']} + {field['offset']}"
            else:
                to_be_assigned_value = f"data_res * {field['scale']} + {field['offset']}"

            # Assign the final result
            if field_name in msg["value_tables"]:  # Enum
                code += f"result.{field_name} = static_cast<{msg_name}::{field_name}Enum>({to_be_assigned_value});\n"
            else:
                code += f"result.{field_name} = {to_be_assigned_value};\n"

        # Close guarding if statement if the current field is under multiplex
        if field["multiplex_value"] != None:
            code += "}\n"
        code += "\n"

    # Close the function
    code += "\nreturn result;\n}\n\n"

    return code


def addEncodingMethod(code: str, msg_name: str, msg: dict) -> str:
    # Create the function signature
    code += f"static inline std::optional<std::array<uint8_t, 8>> from{msg_name}ToMsg(const {msg_name}& data)" + "{\n"

    # Create the output data
    code += "std::array<uint8_t, 8> result;\n"
    code += "std::memset(result.data(), 0, 8);\n\n"
    code += "uint64_t result_data = 0;\n"
    code += f"float float_result_memcpy = 0;\n"
    code += f"double double_result_memcpy = 0;\n"
    code += "uint64_t field_data = 0;\n\n"

    # If present, first decode the multiplexor signal
    fields = list(msg["fields"].keys())

    if msg["multiplexor"] != None:
        fields.remove(msg["multiplexor"])
        fields.insert(0, msg["multiplexor"])

    for field_name in fields:
        field = msg["fields"][field_name]

        # Add guarding if statement if the current field is under multiplex
        if field["multiplex_value"] != None:
            code += f"if(static_cast<int64_t>(data.{msg['multiplexor']}) == {field['multiplex_value']})" + "{"

        # Create the unsigned value that has to be written in the data buffer
        field_value_ref = f"data.{field_name}" if field[
            "multiplex_value"] == None else f"data.{field_name}.value_or(static_cast<{field['type']}>(0))"

        # In case it is an enum, change field_value_ref in order to include a casting to the int64_t type
        # such that math is possible with the data
        field_value_ref = f"static_cast<int64_t>({field_value_ref})" if field_name in msg["value_tables"].keys(
        ) else field_value_ref

        # If float input is nan return nullopt
        if field["is_float"]:
            code += f"if(std::isnan({field_value_ref}))\n"
            code += "return std::nullopt;\n\n"

            # A Float value that is encoded with an integer one, cannot surpass the 2^63 limit.
            # This is due to the llroundl function which outputs a signed result (because floats are signed).
            # Therefore the full 64 bits spectrum cannot be covered and the result should be considered invalid.
            if field["float_size"] == 0:
                code += f"if(std::fabs(({field_value_ref} - {field['offset']}) / {field['scale']}) > {2**63 - 1}u)"
                code += "return std::nullopt;\n\n"

        # If it is not a declared float value, descale/deoffset it and encode it like a uint value
        if field["float_size"] == 0:
            # If the value is a floating point, round it after deoffset and descaling. It is needed
            # because during the cast operation to uint64 (to be then encoded), it could happen
            # that a double 2405 becomes 2404 (because of precision issues).
            rounded_field = f"std::llroundl(({field_value_ref} - {field['offset']}) / {field['scale']})" if field[
                "is_float"] else f"({field_value_ref} - {field['offset']}) / {field['scale']}"

            code += f"field_data = static_cast<uint64_t>({rounded_field}) & {2**field['length'] - 1}u;\n"
        elif field["float_size"] == 32:
            code += f"field_data = 0;\n"
            code += f"float_result_memcpy = ({field_value_ref} - {field['offset']}) / {field['scale']};\n"
            code += f"std::memcpy(&field_data, &float_result_memcpy, sizeof(float));\n"
        elif field["float_size"] == 64:
            code += f"field_data = 0;\n"
            code += f"double_result_memcpy = ({field_value_ref} - {field['offset']}) / {field['scale']};\n"
            code += f"std::memcpy(&field_data, &double_result_memcpy, sizeof(double));\n"

        if field["endianness"] == 1:  # Little endian
            code += f"result_data |= (field_data << {field['start_bit']});\n"
        elif field["endianness"] == 0:  # Big endian
            code += f"field_data = (field_data << {64 - (field['start_bit'] + field['length'])});\n"
            code += f"swap_endian(&field_data, sizeof(field_data));\n"
            code += f"result_data |= field_data;\n"

        # Close guarding if statement if the current field is under multiplex
        if field["multiplex_value"] != None:
            code += "}\n"
        code += "\n"

    # Copy inside the result, the encoded data
    code += "std::memcpy(result.data(), &result_data, sizeof(result_data));\n"

    # Close the function
    code += "\n return result;\n}\n\n"
    return code


def addEncodingMethodROS(code: str, msg_name: str, msg: dict) -> str:
    # Create the function signature
    code += f"static inline std::optional<can_msgs::msg::Frame> from{msg_name}ToMsgROS(const {msg_name}& data)" + "{\n"

    # Create the output data
    code += "can_msgs::msg::Frame result;\n"

    # Call the byte encoding method
    code += f"auto encoded = from{msg_name}ToMsg(data);\n"
    code += f"if(!encoded.has_value()) return std::nullopt;\n"
    code += f"result.data = encoded.value();\n\n"

    # Fill all the message info
    code += f"result.id = {msg['id']};\n"
    code += f"result.dlc = {msg['length']};\n"
    code += f"result.is_error = false;\n"
    code += f"result.is_rtr = false;\n"
    code += f"result.is_extended = {str(msg['is_extended']).lower()};\n"

    # Close the function
    code += "\n return result;\n}\n\n"
    return code


def addConversionMethodFD(code: str, msg_name: str, msg: dict) -> str:
    if msg["length"] < 8:
        print_colored(
            f"[HppFd] Error while parsing {msg_name}. Only messages > 8B should be parsed!", Color.RED, True)
        return code

    # Create the function signature
    code += f"static inline {msg_name} fromMsgTo{msg_name}Fd(const uint8_t * can_msg)" + "{\n"

    # Create the array that stores the big_endian version
    code += f"uint8_t data_rev[{msg['length']}];\n"
    code += f"std::memcpy(data_rev, can_msg, sizeof(data_rev));\n"
    code += f"swap_endian(data_rev, {msg['length']});\n"

    # Create a data variable that stores the data to be converted (+ an extra variable
    # because the field could be <= 64 bits but still not aligned, so an extra variable is needed
    # as support for those extra bits).
    code += f"uint64_t data = 0, data_res = 0;\n"
    code += f"[[maybe_unused]] uint8_t data_next = 0;\n\n"
    code += f"float float_result_memcpy = 0;\n"
    code += f"double double_result_memcpy = 0;\n"
    code += f"{msg_name} result;\n"
    code += "\n"

    fields = list(msg["fields"].keys())

    # If present, first decode the multiplexor signal
    if msg["multiplexor"] != None:
        fields.remove(msg["multiplexor"])
        fields.insert(0, msg["multiplexor"])

    # For every field decode it
    for field_name in fields:
        field = msg["fields"][field_name]

        # Do not convert the field if it goes beyond 64 bits
        if field["length"] > 64:
            continue

        # Add guarding if statement if the current field is under multiplex
        if field["multiplex_value"] != None:
            code += f"if(static_cast<int64_t>(result.{msg['multiplexor']}) == {field['multiplex_value']})" + "{"

        # To extract the field, cut the array
        cut_byte = field["start_bit"] // 8
        alignment_shift = field["start_bit"] % 8

        # Modify the cut bit such as it does not overflow the data array
        cut_byte = min(cut_byte, msg["length"] - 8)

        # Store the to be assigned final value in this intermediate variable
        # such that if necessary the output value can be casted later
        to_be_assigned_value = ""

        # Check if the field needs the data extension variable
        if (msg["length"] - cut_byte) > 8 and (alignment_shift + field["length"] > 64):
            # Data extension could be needed as the field is > 56 bits.
            # In this branch, the cut_byte is guaranteed to be near the data (not overwritten by the min function).
            if field["endianness"] == 1:
                code += f"std::memcpy(&data, can_msg + {cut_byte}, sizeof(data));\n"
                code += f"data_next = *(can_msg + {cut_byte + 8});\n"

                # The data variable could be not enough to contain the whole field (as the field could be not aligned)
                # To overcome this issue, shift the data and add at the end the data_next field. Shift of the same data size is undefined behavior
                if (alignment_shift != 0):
                    code += f"data = (data >> {alignment_shift}) | (static_cast<uint64_t>(data_next) << {64 - alignment_shift});\n"
                code += f"data_res = (data & {2**field['length'] - 1}u);\n"
            elif field["endianness"] == 0:
                cut_byte_rev = msg["length"] - (cut_byte + 8)
                code += f"std::memcpy(&data, data_rev + {cut_byte_rev}, sizeof(data));\n"
                code += f"data_next = *(data_rev + {cut_byte_rev - 1});\n"
                code += f"data = (data << {alignment_shift}) | (static_cast<uint64_t>(data_next) >> {8 - alignment_shift});\n"

                shift_bits = 64 - (field["length"])
                code += f"data_res = ((data >> {shift_bits}) & {2**field['length'] - 1}u);\n"
        else:
            # Relative start bit with respect to the cut_byte position
            start_bit_rel = field["start_bit"] - cut_byte * 8

            # The field is smaller than the data variable (or the message is at its end).
            # Therefore no data extension is needed
            if field["endianness"] == 1:
                code += f"std::memcpy(&data, can_msg + {cut_byte}, sizeof(data));\n"
                code += f"data_res = ((data >> {start_bit_rel}) & {2**field['length'] - 1}u);\n"
            elif field["endianness"] == 0:
                cut_byte_rev = msg["length"] - (cut_byte + 8)
                code += f"std::memcpy(&data, data_rev + {cut_byte_rev}, sizeof(data));\n"

                shift_bits = 64 - (start_bit_rel + field["length"])
                code += f"data_res = ((data >> {shift_bits}) & {2**field['length'] - 1}u);\n"

        # If declared float, extract the value directly by copying the data
        if field["float_size"] == 32:
            code += f"std::memcpy(&float_result_memcpy, &data_res, sizeof(float));\n"
            code += f"result.{field_name} = float_result_memcpy * {field['scale']} + {field['offset']};\n"
        elif field["float_size"] == 64:
            code += f"std::memcpy(&double_result_memcpy, &data_res, sizeof(double));\n"
            code += f"result.{field_name} = double_result_memcpy * {field['scale']} + {field['offset']};\n"
        else:
            # In case needed (if the number is expressed with two's complement), extend the sign bit when shifting
            if field["sign"] == "-":
                to_be_assigned_value = f"((std::bit_cast<int64_t>(data_res) << {64 - field['length']}) >> {64 - field['length']}) * {field['scale']} + {field['offset']}"
            else:
                to_be_assigned_value = f"data_res * {field['scale']} + {field['offset']}"

            # Assign the final result
            if field_name in msg["value_tables"]:  # Enum
                code += f"result.{field_name} = static_cast<{msg_name}::{field_name}Enum>({to_be_assigned_value});\n"
            else:
                code += f"result.{field_name} = {to_be_assigned_value};\n"

        # Close guarding if statement if the current field is under multiplex
        if field["multiplex_value"] != None:
            code += "}\n"
        code += "\n"

    # Close the function
    code += "\nreturn result;\n}\n\n"

    return code


def addEncodingMethodFd(code: str, msg_name: str, msg: dict) -> str:
    if msg["length"] < 8:
        print_colored(
            f"[HppFd] Error while parsing {msg_name}. Only messages > 8B should be parsed!", Color.RED, True)
        return code

    # Create the function signature
    code += f"static inline std::optional<std::array<uint8_t, {msg['length']}>> from{msg_name}ToMsgFd(const {msg_name}& data)" + "{\n"

    # Create the output data
    code += f"std::array<uint8_t, {msg['length']}> result;\n"
    code += f"std::memset(result.data(), 0, {msg['length']});\n"
    code += f"float float_result_memcpy = 0;\n"
    code += f"double double_result_memcpy = 0;\n"
    code += "uint64_t result_data = 0;\n"
    code += "uint64_t field_data = 0;\n"
    code += "[[maybe_unused]] uint8_t* result_data_next;\n"
    code += "[[maybe_unused]] uint8_t data_next = 0;\n\n"

    # If present, first decode the multiplexor signal
    fields = list(msg["fields"].keys())

    if msg["multiplexor"] != None:
        fields.remove(msg["multiplexor"])
        fields.insert(0, msg["multiplexor"])

    for field_name in fields:
        field = msg["fields"][field_name]

        # Do not convert the filed if it goes beyond 64 bits
        if field["length"] > 64:
            continue

        # Add guarding if statement if the current field is under multiplex
        if field["multiplex_value"] != None:
            code += f"if(static_cast<int64_t>(data.{msg['multiplexor']}) == {field['multiplex_value']})" + "{"

        # To extract the field, cut the array
        cut_byte = field["start_bit"] // 8
        alignment_shift = field["start_bit"] % 8

        # Modify the cut bit such as it does not overflow the data array
        cut_byte = min(cut_byte, msg["length"] - 8)

        # Create the unsigned value that has to be written in the data buffer
        field_value_ref = f"data.{field_name}" if field[
            "multiplex_value"] == None else f"data.{field_name}.value_or(static_cast<{field['type']}>(0))"

        # In case it is an enum, change field_value_ref in order to include a casting to the int64_t type
        # such that math is possible with the data
        field_value_ref = f"static_cast<int64_t>({field_value_ref})" if field_name in msg["value_tables"].keys(
        ) else field_value_ref

        # If float input is nan return nullopt
        if field["is_float"]:
            code += f"if(std::isnan({field_value_ref}))\n"
            code += "return std::nullopt;\n\n"

            # A Float value that is encoded with an integer one, cannot surpass the 2^63 limit.
            # This is due to the llroundl function which outputs a signed result (because floats are signed).
            # Therefore the full 64 bits spectrum cannot be covered and the result should be considered invalid.
            if field["float_size"] == 0:
                code += f"if(std::fabs(({field_value_ref} - {field['offset']}) / {field['scale']}) > {2**63}u)"
                code += "return std::nullopt;\n\n"

        # If it is not a declared float value, descale/deoffset it and encode it like a uint value
        if field["float_size"] == 0:
            # If the value is a floating point, round it after deoffset and descaling. It is needed
            # because during the cast operation to uint64 (to be then encoded), it could happen
            # that a double 2405 becomes 2404 (because of precision issues).
            rounded_field = f"std::llroundl(({field_value_ref} - {field['offset']}) / {field['scale']})" if field[
                "is_float"] else f"({field_value_ref} - {field['offset']}) / {field['scale']}"

            code += f"field_data = static_cast<uint64_t>({rounded_field}) & {2**field['length'] - 1}u;\n"
        elif field["float_size"] == 32:
            code += f"field_data = 0;\n"
            code += f"float_result_memcpy = ({field_value_ref} - {field['offset']}) / {field['scale']};\n"
            code += f"std::memcpy(&field_data, &float_result_memcpy, sizeof(float));\n"
        elif field["float_size"] == 64:
            code += f"field_data = 0;\n"
            code += f"double_result_memcpy = ({field_value_ref} - {field['offset']}) / {field['scale']};\n"
            code += f"std::memcpy(&field_data, &double_result_memcpy, sizeof(double));\n"

        # Check if the field needs the data extension variable
        if (msg["length"] - cut_byte) > 8 and (alignment_shift + field["length"] > 64):
            if field["endianness"] == 1:
                # Get the last byte inside the data next
                code += f"std::memcpy(&result_data, result.data() + {cut_byte}, sizeof(result_data));\n"
                code += f"result_data_next = result.data() + {cut_byte + 8};\n"
                code += f"data_next = (field_data >> 56) & 0xFF;\n"
                code += f"result_data |= (field_data << {alignment_shift});\n"

                # Shift of the same data size is undefined behavior
                if (alignment_shift != 0):
                    code += f"*result_data_next |= data_next >> {8 - alignment_shift};\n"
                code += f"std::memcpy(result.data() + {cut_byte}, &result_data, sizeof(result_data));\n"
            elif field["endianness"] == 0:
                code += f"std::memcpy(&result_data, result.data() + {cut_byte}, sizeof(result_data));\n"
                code += f"result_data_next = result.data() + {cut_byte + 8};\n"
                code += f"data_next = field_data & 0xFF;\n"
                code += f"field_data = field_data >> {(alignment_shift + field['length']) % 8};\n"
                code += f"swap_endian(&field_data, sizeof(field_data));\n"
                code += f"result_data |= field_data;\n"

                # Shift of the same data size is undefined behavior
                if (((alignment_shift + field['length']) % 8) != 0):
                    code += f"*result_data_next |= data_next << {8 - ((alignment_shift + field['length']) % 8)};\n"
                code += f"std::memcpy(result.data() + {cut_byte}, &result_data, sizeof(result_data));\n"
        else:
            # Relative start bit with respect to the cut_byte position
            start_bit_rel = field["start_bit"] - cut_byte * 8

            if field["endianness"] == 1:
                code += f"std::memcpy(&result_data, result.data() + {cut_byte}, sizeof(result_data));\n"
                code += f"result_data |= (field_data << {start_bit_rel});\n"
                code += f"std::memcpy(result.data() + {cut_byte}, &result_data, sizeof(result_data));\n"
            elif field["endianness"] == 0:
                code += f"std::memcpy(&result_data, result.data() + {cut_byte}, sizeof(result_data));\n"
                code += f"field_data = (field_data << {64 - (start_bit_rel + field['length'])});\n"
                code += f"swap_endian(&field_data, sizeof(field_data));\n"
                code += f"result_data |= field_data;\n"
                code += f"std::memcpy(result.data() + {cut_byte}, &result_data, sizeof(result_data));\n"

        # Close guarding if statement if the current field is under multiplex
        if field["multiplex_value"] != None:
            code += "}\n"
        code += "\n"

    # Close the function
    code += "\nreturn result;\n}\n\n"
    return code


def addEncodingMethodFdROS(code: str, msg_name: str, msg: dict) -> str:
    if msg["length"] < 8:
        print_colored(
            f"[HppFd] Error while parsing {msg_name}. Only messages > 8B should be parsed!", Color.RED, True)
        return code

    # Create the function signature
    code += f"static inline std::optional<can_fd_msgs::msg::CanFdReadyFrame> from{msg_name}ToMsgFdROS(const {msg_name}& data)" + "{\n"

    # Create the output data
    code += "can_fd_msgs::msg::CanFdReadyFrame result;\n"
    code += f"result.data.resize({msg['length']});\n"
    code += "static const std::map<uint8_t, uint8_t> can_fd_dlc_by_max_length = {{8, 8}, {12, 9}, {16, 10}, {20, 11}, {24, 12}, {32, 13}, {48, 14}, {64, 15}};\n"
    code += f"auto dlc = can_fd_dlc_by_max_length.lower_bound({msg['length']});\n"
    code += "if(dlc == can_fd_dlc_by_max_length.end()) return std::nullopt;\n"

    # Call the byte encoding method
    code += f"auto encoded = from{msg_name}ToMsgFd(data);\n"
    code += f"if(!encoded.has_value()) return std::nullopt;\n\n"
    code += f"for(uint16_t i = 0; i < {msg['length']}; i++) result.data[i] = encoded.value()[i];\n\n"

    # Fill all the message info
    code += f"result.id = {msg['id']};\n"
    code += "result.dlc = dlc->second;\n"
    code += f"result.is_error = false;\n"
    code += f"result.is_rtr = false;\n"
    code += f"result.is_extended = {str(msg['is_extended']).lower()};\n"

    # Close the function
    code += "\n return result;\n}\n\n"
    return code


def addSwapEndiannessFunction(code: str) -> str:
    code += '''
    // Function to swap endianness of every object
    static inline void swap_endian(void * data, uint8_t byte_length){
        uint8_t * ref = reinterpret_cast<uint8_t*>(data);
        for (size_t k = 0; k < byte_length / 2; k++){
            uint8_t temp = ref[k];
            ref[k] = ref[byte_length - k - 1];
            ref[byte_length - k - 1] = temp;
        }
    }\n
    '''
    return code


def addDefaultDecodingFunction(code: str) -> str:
    code += '''
    // This templated function is the specialized for every can dbc message, creating a way to decode every
    // message type. The default behavior (no specialization detected) does not compile.
    template <typename T>
    static inline T decodeFromMsg(const uint8_t * data){
        throw std::runtime_error("The requested data type is not present in this DBC file!");
    }\n
    '''
    return code


def addMsgsEnum(code: str, dbc: dict) -> str:
    # Create the enum
    code += "enum : uint32_t {\n"

    # For every message add its entry
    for msg in dbc:
        # Add the message ID
        code += f"ID_{msg} = {dbc[msg]['id']},\n"

    # Close the enum
    code += "};\n\n"

    return code


def buildHppFile(dbc: dict, class_name: str, include_ros2: bool = False) -> str:
    output_string = ""

    # Add the an enum which maps the message name with its id
    output_string = addMsgsEnum(output_string, dbc)

    # Add the default function to decode the can msg
    output_string = addDefaultDecodingFunction(output_string)

    # Add the swap endian function
    output_string = addSwapEndiannessFunction(output_string)

    # For every data message, create the struct
    for msg in dbc:
        output_string = addStruct(output_string, msg, dbc[msg])
        if dbc[msg]["length"] <= 8:
            # Can messages under 8 bytes belong to the standard can handler
            output_string = addConversionMethod(output_string, msg, dbc[msg])
            output_string = addEncodingMethod(output_string, msg, dbc[msg])

            # Add the ros2 utilities only if requested by the user
            if include_ros2:
                output_string = addEncodingMethodROS(
                    output_string, msg, dbc[msg])
        else:
            output_string = addConversionMethodFD(output_string, msg, dbc[msg])
            output_string = addEncodingMethodFd(output_string, msg, dbc[msg])

            # Add the ros2 utilities only if requested by the user
            if include_ros2:
                output_string = addEncodingMethodFdROS(
                    output_string, msg, dbc[msg])

    # Add the wrapping class
    output_string = addWrappingClass(output_string, class_name)

    # For every message, specialize the decoding templated function with the specific type
    for msg in dbc:
        output_string = specializeDecodingFunction(
            output_string, msg, dbc[msg], class_name)

    # Add the namespace and write the file
    output_string = addNamespace(output_string, "dbc_codegen")

    # Add the include directives
    output_string = addIncludes(output_string, include_ros2)

    return dbcutils.cppLicenseComment() + output_string


def writeHppFile(args: dict, output_hpp: str):
    temp_filename = args["output_file"] + ".temp"

    # Create the parents directory if not found
    os.makedirs(os.path.dirname(args["output_file"]), exist_ok=True)

    # Open the output temp file
    output_file = open(temp_filename, "w+", encoding="latin-1")
    output_file.write(output_hpp)
    output_file.close()

    # Format the temp file
    lc = ["clang-format", "-i", temp_filename]
    retcode = subprocess.call(lc)

    # If the output file is not present, directly rename the temp file into the supposed one
    if (not os.path.exists(args["output_file"])):
        lc = ["mv", temp_filename, args["output_file"]]
        retcode = subprocess.call(lc)
    else:
        # Compute sha256 of the present file
        sha256_current = ComputeSha256(args["output_file"])
        sha256_new = ComputeSha256(temp_filename)

        # Compare the two files and if different overwrite the existing one
        if (sha256_new != sha256_current):
            # Remove old file
            lc = ["rm", args["output_file"]]
            retcode = subprocess.call(lc)

            # Move the new one
            lc = ["mv", temp_filename, args["output_file"]]
            retcode = subprocess.call(lc)

            print_colored(f"[Output] Updated file: {args['output_file']}",
                          Color.GREEN, True)
        else:
            lc = ["rm", temp_filename]
            retcode = subprocess.call(lc)


if __name__ == "__main__":
    # Read user arguments
    args = parseArguments()
    checkArguments(args)

    # Parse the dbc file
    dbc = parseDBC(args)

    # Build the final hpp file
    output_hpp = buildHppFile(dbc, args["class_name"], args["include_ros2"])

    # Write the hpp to the output file
    writeHppFile(args, output_hpp)
