# DBC Codegen

The <b>DBC Codegen</b> project supplies python3 scripts that turn a CAN database file (`.dbc`) into a standalone C++20 header with typed structure and encoding/decoding CAN/CAN-FD frames methods. 

Every message and every field can be <b>automatically tested</b> with the usage of a second script that produces Catch2 unit tests that encode signal values, decode the resulting frames, and compare the results with the inputs. The tests also exercise edge cases such as multiplexed signals and floating-point NaNs.

Writing a CAN interface by hand means copying bit positions, byte order, sign, scaling factors, and offsets from the DBC into code. A single misplaced bit or incorrect offset can change the meaning of a signal. Generating the helpers from the DBC reduces those transcription errors and lets you regenerate the interface when the specification changes.

## Software Requirements

| Requirements | Task |
| --- | --- |
| [Python 3](https://www.python.org/) | Run the scripts to generate code and unit tests from the DBC file|
| [Clang Format](https://clang.llvm.org/docs/ClangFormat.html) | Tool needed used by the scripts to format in clean way the output C++ files for debugging and human readability purposes |
| [Catch2 V3](https://github.com/catchorg/catch2) | Testing engine used by the code generated unit tests |
| GCC | A C++20 compiler targeting a little-endian platform |
| (Optional) [ROS2](https://www.ros.org/) | A ROS2 environment providing `can_msgs/msg/frame.hpp` and `can_fd_msgs/msg/can_fd_ready_frame.hpp` |

## Usage

### Generate Code From DBC

Use `dbctohpp.py` to turn your DBC file into a C++ header. This example uses the DBC included in the repository:

```sh
python3 dbctohpp.py example/dbc/test_can.dbc TestCan example/codegen/dbc_codegen/test_can.hpp
```

The arguments are the DBC path, the C++ class name, and the output header path. Add `--ros2` if you also need ROS2 frame encoders.

### Generate Unit Tests

Use `dbctotests.py` with the same DBC file and class name:

```sh
python3 dbctotests.py example/dbc/test_can.dbc test_can TestCan example/codegen/test_can_tests.cpp
```

The second argument, `test_can`, is the header name without `.hpp`. It tells the tests to include `<dbc_codegen/test_can.hpp>`. The last argument is the output path for the Catch2 test source. If you generated ROS2 encoders, add `--ros2` here to test them too.

## Build Example

Run these commands from the repository root. Each build target generates the files it needs.

```sh
make generate         # Generate the C++ header for test_can.dbc
make tests            # Generate, compile, and run the Catch2 unit tests
make subscriber_test  # Build and run the subscriber example
make clean            # Remove generated files and executables from example/codegen/
```

The [subscriber example](example/dbc_subscriber.cpp) registers a callback, decodes a simulated `TEST_CAN_FD_GENERAL_PURPOSE` frame, and prints its timestamp and signal values. It runs without CAN hardware or ROS2.

## Acknowledgements

The **PoliMOVE Autonomous Racing Team** is a research team at Politecnico di Milano. Its researchers develop the software that drives autonomous race cars in international competitions. On the track, the software must determine where the car is, choose a path, control the car at racing speeds and perceive opponents. Bringing those pieces together gives the team a way to test autonomous driving research on real vehicles and challenging environments.

I wrote DBC Codegen tools during my time with PoliMOVE. I wanted us to be able to turn DBC definitions directly into C++ and regenerate the code whenever a signal changed, reducing the possibility of human errors and enabling fast and precise tests. I’m grateful and proud to have contributed this part of the team’s work.
