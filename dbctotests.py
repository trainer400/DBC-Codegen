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
from enum import Enum
import os
import subprocess
import sys
import dbcutils
from dbcutils import print_colored, Color, ComputeSha256


def parseArguments() -> dict:
    # Parse arguments from the user
    parser = argparse.ArgumentParser(
        description="Generate a Catch2 C++ test source for a DBC and its generated header.")

    parser.add_argument('in', type=str, help='Input file path (.dbc file)')
    parser.add_argument(
        'hpp_name', type=str, help='Generated header stem (e.g. test_can for <dbc_codegen/test_can.hpp>)')
    parser.add_argument(
        'name', type=str, help='Class name used when generating the header')
    parser.add_argument(
        'out', type=str, help='Output test source path (.cpp file)')
    parser.add_argument(
        '--ros2', dest='include_ros2', action='store_true',
        help='Test the generated ROS2 frame encoders')
    args = parser.parse_args()

    result = {}
    result["input_file"] = str(getattr(args, 'in'))
    result["hpp_name"] = str(getattr(args, 'hpp_name'))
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


def addFloatComparisonFunction(code: str) -> str:
    code += """
      static bool approximatelyEqual(double a, double b, double epsilon) {
        double module = std::max(std::fabs(a), std::fabs(b));
        return std::fabs(a - b) <= std::max(module * epsilon, std::fabs(epsilon));
      }\n
    """

    return code


def addTestingMethod(code: str, msg_name: str, msg: dict, class_name: str, include_ros2: bool = False) -> str:
    # Create the test function signature
    code += f"TEST_CASE(\"test_{msg_name}_{class_name}\")" + "{\n"

    # Create the encoding message structure
    code += f"dbc_codegen::{class_name}::{msg_name} test_struct;\n\n"

    # Testing loop
    code += f"for(size_t i = 0; i < 1024; i++)" + "{\n"

    # Check if it is an fd message
    fd = "" if msg["length"] <= 8 else "Fd"

    # Assign every test field
    fields = list(msg["fields"].keys())
    for field_name in fields:
        field = msg["fields"][field_name]

        # Multiply the random block to get more random data > 32 bits
        rand_block = "rand()"
        if field["length"] > 32:
            rand_block = "((static_cast<uint64_t>(rand()) << 32) | static_cast<uint64_t>(rand()))"

        # Check if it is an enum
        if field_name in msg["value_tables"]:
            if field["sign"] == "+":
                code += f"test_struct.{field_name} = static_cast<dbc_codegen::{class_name}::{msg_name}::{field_name}Enum>(static_cast<int64_t>({rand_block} & {2**(field['length']) - 1}u) * {field['scale']} + {field['offset']});\n"
            else:
                code += f"test_struct.{field_name} = static_cast<dbc_codegen::{class_name}::{msg_name}::{field_name}Enum>((static_cast<int64_t>({rand_block} & {2**(field['length']) - 1}u) - {(2**(field['length']) // 2)}u) * {field['scale']} + {field['offset']});\n"
        elif field["float_size"] != 0:
            # Declared float, expected memcpy
            code += f"test_struct.{field_name} = ((rand() % 2) - 1) * rand() / 1000.0f;\n"
        else:
            if field["is_float"]:
                # Compute the range that the test value has to follow depending on the scale + offset
                if field["sign"] == "+":
                    code += f"test_struct.{field_name} = static_cast<double>({rand_block} & {2**(field['length']) - 1}u) * {field['scale']} + {field['offset']};\n"
                else:
                    code += f"test_struct.{field_name} = static_cast<double>(static_cast<int64_t>({rand_block} & {2**(field['length']) - 1}u) - (static_cast<int64_t>(1) << {field['length']-1})) * {field['scale']} + {field['offset']};\n"
            else:
                # Different behaviors depending on the field sign
                # Compute the range that the test value has to follow depending on the scale + offset.
                # There could be overflows doing the following operations but, this could mean that the struct field generated from the dbc
                # is not capable of covering all the bit-space that the single signal provides. This means that there could be an error
                # on the dbc file (with the scaling and offset factors) and therefore is not an issue with the tests consistency.
                # Either way, with an overflow/underflow scenario, the test is still valid because it is agnostic on the specific data content,
                # as the test tries to catch encoding/decoding issues.
                if field["sign"] == "+" and field["scale"] > 0 and field["offset"] >= 0:
                    code += f"test_struct.{field_name} = static_cast<uint64_t>({rand_block} & {2**(field['length']) - 1}u) * {field['scale']} + {field['offset']};\n"
                elif field["sign"] == "+":
                    code += f"test_struct.{field_name} = static_cast<int64_t>({rand_block} & {2**(field['length']) - 1}u) * {field['scale']} + {field['offset']};\n"
                else:
                    code += f"test_struct.{field_name} = (static_cast<int64_t>({rand_block} & {2**(field['length']) - 1}u) - (static_cast<int64_t>(1) << {field['length'] - 1})) * {field['scale']} + {field['offset']};\n"

    # Encode the message using the code generated library
    code += f"auto encoded_data = dbc_codegen::{class_name}::from{msg_name}ToMsg{fd}(test_struct).value();\n\n"

    if include_ros2:
        code += f"auto frame = dbc_codegen::{class_name}::from{msg_name}ToMsg{fd}ROS(test_struct);\n"
        code += "REQUIRE(frame.has_value());\n"
        code += f"REQUIRE(frame->id == {msg['id']});\n"
        code += "REQUIRE(frame->data.size() == encoded_data.size());\n"
        code += "REQUIRE(std::memcmp(frame->data.data(), encoded_data.data(), encoded_data.size()) == 0);\n"

    code += f"auto decoded_data = dbc_codegen::{class_name}::fromMsgTo{msg_name}{fd}(encoded_data.data());\n"

    # Check the decoded message with codegen library
    for field_name in fields:
        field = msg["fields"][field_name]

        # If multiplexed value, add the optional .value() at the end of the reference
        optional = ".value()" if field["multiplex_value"] != None else ""

        # Require condition that is added to the code
        require_statement = ""

        # Check that the fields are equal depending on the type
        if field_name in msg["value_tables"]:
            require_statement += f"REQUIRE(decoded_data.{field_name}{optional} == test_struct.{field_name}{optional});\n"
        else:
            if field["is_float"]:
                require_statement += f"REQUIRE(approximatelyEqual(decoded_data.{field_name}{optional}, test_struct.{field_name}{optional}, 0.000001f));\n"
            else:
                require_statement += f"REQUIRE(decoded_data.{field_name}{optional} == test_struct.{field_name}{optional});\n"

        # If multiplexing value, add if statement to check wether the multiplexor is equal to the multiplex value
        if field["multiplex_value"] != None:
            code += f"if (static_cast<int64_t>(test_struct.{msg['multiplexor']}) == {field['multiplex_value']})" + "{\n"
            code += require_statement
            code += "}\n"
        else:
            # Add the require statement into the code
            code += require_statement

    # Close the testing loop
    code += "}\n"
    code += "}\n\n"

    return code


# The method adds a catch2 test method to test the computed boundaries for every field (MAX, MIN and NaN if possible)
def addBoundariesTestingMethod(code: str, msg_name: str, msg: dict, class_name: str):
    # Create the test function signature
    code += f"TEST_CASE(\"test_{msg_name}_{class_name}_boundaries\")" + "{\n"

    # Check if it is an fd message
    fd = "" if msg["length"] <= 8 else "Fd"

    # Create the encoding message structure
    code += f"dbc_codegen::{class_name}::{msg_name} test_struct, decoded_data;\n"
    code += f"auto encoded_data = dbc_codegen::{class_name}::from{msg_name}ToMsg{fd}(test_struct);\n\n"

    # Add the NaN test for float values
    fields = list(msg["fields"].keys())
    for field_name in fields:
        field = msg["fields"][field_name]

        # If the field is float test the NaN option
        if field["is_float"]:
            # Init the struct again
            code += f"test_struct = dbc_codegen::{class_name}::{msg_name}{{}};\n"

            # Assign the NaN
            code += f"test_struct.{field_name} = std::numeric_limits<double>::quiet_NaN();\n"

            # If the value is multiplexed, assign the multiplexor the correct value
            if field["multiplex_value"] != None:
                # In case the multiplexor is a enum, cast the value to the corresponding enum class
                if msg['multiplexor'] in msg["value_tables"]:
                    code += f"test_struct.{msg['multiplexor']} = static_cast<dbc_codegen::{class_name}::{msg_name}::{msg['multiplexor']}Enum>({field['multiplex_value']});\n"
                else:
                    code += f"test_struct.{msg['multiplexor']} = {field['multiplex_value']};\n"

            # Require the encoding method to fail
            code += f"encoded_data = dbc_codegen::{class_name}::from{msg_name}ToMsg{fd}(test_struct);\n"
            code += f"REQUIRE_FALSE(encoded_data.has_value());\n"

    code += "\n"

    # Add the max test for every value
    for field_name in fields:
        field = msg["fields"][field_name]

        # Test if the field is not float IEEE754
        if field["float_size"] != 0:
            continue

        # Init the struct again
        code += f"test_struct = dbc_codegen::{class_name}::{msg_name}{{}};\n"

        # The maximum possible value for the current field
        max_value = 0

        # If the field is a float (with scaling and offset) or an integer, find the max value using the scaling + offset.
        # A maximum of 63 bits is kept because the std::llroundl function returns a round with sign. The mandatory
        # round function precludes the usage of a full 64 bit unsigned value.
        max_bit_value = 2**min(63, field["length"]) - \
            1 if field["sign"] == "+" else 2**(field["length"] - 1) - 1

        if field_name in msg["value_tables"]:
            code += f"test_struct.{field_name} = static_cast<dbc_codegen::{class_name}::{msg_name}::{field_name}Enum>({max_bit_value * field['scale'] + field['offset']});\n"
        else:
            code += f"test_struct.{field_name} = {max_bit_value * field['scale'] + field['offset']};\n"

        max_value = max_bit_value * field['scale'] + field['offset']

        # If the value is multiplexed, assign the multiplexor the correct value
        optional = ""
        if field["multiplex_value"] != None:
            # In case the multiplexor is a enum, cast the value to the corresponding enum class
            if msg['multiplexor'] in msg["value_tables"]:
                code += f"test_struct.{msg['multiplexor']} = static_cast<dbc_codegen::{class_name}::{msg_name}::{msg['multiplexor']}Enum>({field['multiplex_value']});\n"
            else:
                code += f"test_struct.{msg['multiplexor']} = {field['multiplex_value']};\n"
            optional = ".value()"

        # Encode the data and verify that the value is correct
        code += f"encoded_data = dbc_codegen::{class_name}::from{msg_name}ToMsg{fd}(test_struct);\n"
        code += f"decoded_data = dbc_codegen::{class_name}::fromMsgTo{msg_name}{fd}(encoded_data.value().data());\n"

        if field["is_float"]:
            code += f"REQUIRE(approximatelyEqual(decoded_data.{field_name}{optional}, {max_value},  0.000001f));\n"
        elif field_name in msg["value_tables"]:
            code += f"REQUIRE(static_cast<int64_t>(decoded_data.{field_name}{optional}) == {max_value});\n"
        else:
            code += f"REQUIRE(decoded_data.{field_name}{optional} == {max_value});\n"

    # Add the min test for every value
    for field_name in fields:
        field = msg["fields"][field_name]

        # Test if the field is not float IEEE754
        if field["float_size"] != 0:
            continue

        # Init the struct again
        code += f"test_struct = dbc_codegen::{class_name}::{msg_name}{{}};\n"

        # The minimum possible value for the current field
        min_value = 0

        # If the field is a float (with scaling and offset) or an integer, find the max value using the scaling + offset.
        # A maximum of 63 bits is kept because the std::llroundl function returns a round with sign. The mandatory
        # round function precludes the usage of a full 64 bit unsigned value.
        min_bit_value = 0 if field["sign"] == "+" else -2**(
            field["length"] - 1)

        if field_name in msg["value_tables"]:
            code += f"test_struct.{field_name} = static_cast<dbc_codegen::{class_name}::{msg_name}::{field_name}Enum>({min_bit_value * field['scale'] + field['offset']});\n"
        else:
            code += f"test_struct.{field_name} = {min_bit_value * field['scale'] + field['offset']};\n"

        min_value = min_bit_value * field['scale'] + field['offset']

        # If the value is multiplexed, assign the multiplexor the correct value
        optional = ""
        if field["multiplex_value"] != None:
            # In case the multiplexor is a enum, cast the value to the corresponding enum class
            if msg['multiplexor'] in msg["value_tables"]:
                code += f"test_struct.{msg['multiplexor']} = static_cast<dbc_codegen::{class_name}::{msg_name}::{msg['multiplexor']}Enum>({field['multiplex_value']});\n"
            else:
                code += f"test_struct.{msg['multiplexor']} = {field['multiplex_value']};\n"
            optional = ".value()"

        # Encode the data and verify that the value is correct
        code += f"encoded_data = dbc_codegen::{class_name}::from{msg_name}ToMsg{fd}(test_struct);\n"
        code += f"decoded_data = dbc_codegen::{class_name}::fromMsgTo{msg_name}{fd}(encoded_data.value().data());\n"

        if field["is_float"]:
            code += f"REQUIRE(approximatelyEqual(decoded_data.{field_name}{optional}, {min_value},  0.000001f));\n"
        elif field_name in msg["value_tables"]:
            code += f"REQUIRE(static_cast<int64_t>(decoded_data.{field_name}{optional}) == {min_value});\n"
        else:
            code += f"REQUIRE(decoded_data.{field_name}{optional} == {min_value});\n"

    code += "}\n\n"
    return code


def addIncludes(code: str, hpp_name: str) -> str:
    includes = "#include <cstdlib>\n#include <cstdint>\n#include <limits>\n#include <optional>\n#include <cstring>\n#include<catch2/catch_session.hpp>\n#include<catch2/catch_test_macros.hpp>\n"
    return includes + f"\n#include <dbc_codegen/{hpp_name}.hpp>\n\n" + code


def buildCppTestFile(dbc: dict, class_name: str, hpp_name: str, include_ros2: bool = False) -> str:
    output_string = ""

    # Add the function to compare floats based on a specific epsilon
    output_string = addFloatComparisonFunction(output_string)

    for msg in dbc:
        output_string = addTestingMethod(
            output_string, msg, dbc[msg], class_name, include_ros2)

        output_string = addBoundariesTestingMethod(
            output_string, msg, dbc[msg], class_name)

    output_string = addIncludes(output_string, hpp_name)

    return dbcutils.cppLicenseComment() + output_string


def writeCppTestFile(args: dict, output_hpp: str):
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
    output_hpp = buildCppTestFile(
        dbc, args["class_name"], args["hpp_name"], args["include_ros2"])

    # Write the hpp to the output file
    writeCppTestFile(args, output_hpp)
