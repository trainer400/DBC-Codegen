# DBC Codegen

The <b>DBC Codegen</b> project supplies python3 scripts that turn a CAN database file (`.dbc`) into a standalone C++20 header with typed structure and encoding/decoding CAN/CAN-FD frames methods. 

Every message and every field can be <b>automatically tested</b> with the usage of a second script that produces Catch2 unit tests that encode signal values, decode the resulting frames, and compare the results with the inputs. The tests also exercise edge cases such as multiplexed signals and floating-point NaNs.

Writing a CAN interface by hand means copying bit positions, byte order, sign, scaling factors, and offsets from the DBC into code. A single misplaced bit or incorrect offset can change the meaning of a signal. Generating the helpers from the DBC reduces those transcription errors and lets you regenerate the interface when the specification changes.

## Software requirements

| Task | Requirements |
| --- | --- |
| Generate and compile the header and test sources | Python 3, `clang-format`, Catch2 v3 for unit testing|
| Compile the generated C++ or the subscriber example | A C++20 compiler targeting a little-endian platform |
| Compile the optional ROS2 helpers | A ROS2 environment providing `can_msgs/msg/frame.hpp` and `can_fd_msgs/msg/can_fd_ready_frame.hpp` |

## Usage

From the repository root, generate a header and its unit tests using the included DBC file.

```sh
python3 dbctohpp.py example/dbc/test_can.dbc TestCan example/codegen/dbc_codegen/test_can.hpp
python3 dbctotests.py example/dbc/test_can.dbc test_can TestCan example/codegen/test_can_tests.cpp
```

For your own DBC, replace the input path in both commands. `TestCan` names the generated C++ class, and `test_can` tells the test generator to include `<dbc_codegen/test_can.hpp>`.

Both commands generate standalone C++ by default. To generate ROS2 frame encoders and their tests, append `--ros2` to both commands and compile with the ROS2 message dependencies above.

## Build Example

Run these commands from the repository root. Each build target generates the files it needs.

```sh
make generate         # Generate the C++ header for test_can.dbc
make tests            # Generate, compile, and run the Catch2 unit tests
make subscriber_test  # Build and run the subscriber example
make clean            # Remove generated files and executables from example/codegen/
```

The [subscriber example](example/dbc_subscriber.cpp) registers a callback, decodes a simulated `TEST_CAN_FD_GENERAL_PURPOSE` frame, and prints its timestamp and signal values. It runs without CAN hardware or ROS2.