# DBC Codegen

The <b>DBC Codegen</b> project supplies python3 scripts that turn a CAN database file (`.dbc`) into a standalone C++20 header with typed structure and encoding/decoding CAN/CAN-FD frames methods. 

Every message and every field can be <b>automatically tested</b> with the usage of a second script that produces Catch2 unit tests that encode signal values, decode the resulting frames, and compare the results with the inputs. The tests also exercise edge cases such as multiplexed signals and floating-point NaNs.

Writing a CAN interface by hand means copying bit positions, byte order, sign, scaling factors, and offsets from the DBC into code. A single misplaced bit or incorrect offset can change the meaning of a signal. Generating the helpers from the DBC reduces those transcription errors and lets you regenerate the interface when the specification changes.

## Software Requirements

| Requirements | Task |
| --- | --- |
| [Python 3](https://www.python.org/) (3.8 or later) | Run the scripts to generate code and unit tests from the DBC file|
| [Clang Format](https://clang.llvm.org/docs/ClangFormat.html) | Tool needed used by the scripts to format in clean way the output C++ files for debugging and human readability purposes |
| [Catch2 V3](https://github.com/catchorg/catch2) | Testing engine used by the code generated unit tests |
| GCC | A C++20 compiler targeting a little-endian platform |
| (Optional) [ROS2](https://www.ros.org/) | A ROS2 environment providing `can_msgs/msg/frame.hpp` and `can_fd_msgs/msg/can_fd_ready_frame.hpp` |

## Usage

### Generate Code From DBC

Use `dbctohpp.py` to turn your DBC file into a C++ header. This example uses the DBC included in the repository:

```sh
python3 dbctohpp.py tests/dbc/test_can.dbc TestCan example/codegen/dbc_codegen/test_can.hpp
```

The arguments are the DBC path, the C++ class name, and the output header path. Add `--ros2` if you also need ROS2 frame encoders.

### Generate Unit Tests

Use `dbctotests.py` with the same DBC file and class name:

```sh
python3 dbctotests.py tests/dbc/test_can.dbc test_can TestCan example/codegen/test_can_tests.cpp
```

The second argument, `test_can`, is the header name without `.hpp`. It tells the tests to include `<dbc_codegen/test_can.hpp>`. The last argument is the output path for the Catch2 test source. If you generated ROS2 encoders, add `--ros2` here to test them too.

## Build Example

Run these commands from the repository root. Each build target generates the files it needs.

```sh
make generate            # Generate the C++ header for test_can.dbc
make example             # Generate, compile, and run the Catch2 unit tests
make subscriber_example  # Build and run the subscriber example
make tests               # Build and run the Catch2 tests under tests/
make clean               # Remove generated files and executables from example/codegen/
```

## Receive CAN/CAN-FD Messages Using DBC Subscriber

The [dbc_subscriber.hpp](include/dbc_utils/dbc_subscriber.hpp) utility simplifies the process of decoding CAN/CAN-FD frames and forwarding the resulting messages to user-defined callbacks. The subscriber uses the frame ID to select the appropriate generated decoder and delivers the decoded message to the corresponding callback. The following four sections illustrate how to decode and handle the `TEST_CAN_FD_GENERAL_PURPOSE` message, as demonstrated in the [subscriber example](example/example_subscriber.cpp).

### User-Defined Callback

```cpp
using namespace dbc_codegen;

void decodeTestMsg(const TestCan::TEST_CAN_FD_GENERAL_PURPOSE &msg) {
  std::cout << "rx_timestamp = " << msg.rx_timestamp << '\n'
            << "FIELD_1_FLOAT = " << msg.FIELD_1_FLOAT << std::endl;
}
```

`TEST_CAN_FD_GENERAL_PURPOSE` is one of the C++ structs generated from the example DBC file. The user must define a callback method that is invoked as the message arrives. In this example, `decodeTestMsg` accesses a decoded signal by name and prints its value alongside the reception timestamp. The generated decoder handles message deserialization, applies the scaling factors and offsets specified in the DBC file, and populates the reception timestamp, allowing the user to work directly with the decoded data.

The example callback returns `void` and accepts a const `TestCan::TEST_CAN_FD_GENERAL_PURPOSE &` argument. Passing the decoded struct by const reference provides read-only access to its contents without introducing unnecessary copies. The subscriber retains ownership of the decoded struct, which is guaranteed to remain valid only for the duration of the callback execution. If another part of the application needs to access the data later, the entire message or the relevant fields must be copied before the callback returns.

### Subscriber Instance

```cpp
dbc_utils::DBCSubscriber<dbc_codegen::TestCan> subscriber;
```

`dbc_codegen::TestCan` is the C++ class generated for the example DBC. Using it as the template argument provides the subscriber with access to the generated decoders for all messages defined in the database. Upon construction, the subscriber's callback map is empty. Since each subscriber instance maintains its own set of registered callbacks, the same instance must be kept alive and used for both callback registration and incoming frame handling. A single subscriber instance can handle multiple message types defined in the same DBC file, each associated with its own callback.

### Subscription to Specific Message

```cpp
subscriber.subscribeToMsg<TestCan::TEST_CAN_FD_GENERAL_PURPOSE>(&decodeTestMsg);
```

The template argument `TestCan::TEST_CAN_FD_GENERAL_PURPOSE` identifies a specific message defined in `TestCan`, providing the subscriber with its numeric CAN ID, expected payload length, and the message type expected by the callback. The `&decodeTestMsg` argument passes a pointer to the callback function, allowing the subscriber to invoke it whenever a matching CAN frame is received.

To handle additional message types, register their corresponding generated types and matching callbacks using the same subscriber instance. Each numeric CAN ID can be associated with only one callback per subscriber instance. Empty callbacks are ignored, and subsequent registration attempts for an already registered CAN ID leave the original callback unchanged.

### Frame Handling and Callback Invocation

```cpp
subscriber.handleCANFrame(msg_id, encoded_msg->size(), encoded_msg->data(), 123456);
```
Call the `handleCANFrame` method whenever the CAN driver receives a data frame. The method accepts the frame's numeric ID, actual payload length in bytes, pointer to the payload, and reception timestamp, in that order. The timestamp unit is application-defined, and the payload buffer must remain valid until the method returns.

<b>Note</b>: For CAN frames, the generated decoder reads an eight-byte buffer even when the message defined in the DBC file has a shorter payload. Therefore, ensure that at least eight bytes are readable from the payload pointer while still passing the actual received payload length to `handleCANFrame`.

In the example above, `handleCANFrame` looks up the registered callback associated with CAN ID 7. The corresponding handler performs the following operations:
- Verifies that the received payload length is at least Message::encoded_data_size;
- Decodes the payload by invoking TestCan::decodeFromMsg<Message>();
- Populates the decoded struct's rx_timestamp field with the supplied timestamp (123456);
- Invokes the registered `decodeTestMsg` callback, passing the decoded struct by const reference.

Frames with unregistered CAN IDs or payloads shorter than the expected encoded message size are silently ignored, without invoking any callback.

Callback execution is synchronous: the callback runs on the same thread that invokes `handleCANFrame` and completes before the method returns. The subscriber releases its registration mutex before decoding the payload and executing user-defined code, allowing callbacks to run concurrently when `handleCANFrame` is invoked from multiple threads. Consequently, users are responsible for ensuring thread safety within their callbacks.

Any exception thrown during message decoding or callback execution is caught by the subscriber, which reports the associated CAN ID to `std::cerr`.

## Acknowledgements

The **PoliMOVE Autonomous Racing Team** is a research team at Politecnico di Milano. Its researchers develop the software that drives autonomous race cars in international competitions. On the track, the software must determine where the car is, choose a path, control the car at racing speeds and perceive opponents. Bringing those pieces together gives the team a way to test autonomous driving research on real vehicles and challenging environments.

I wrote DBC Codegen tools during my time with PoliMOVE. I wanted us to be able to turn DBC definitions directly into C++ and regenerate the code whenever a signal changed, reducing the possibility of human errors and enabling fast and precise tests. I’m grateful and proud to have contributed this part of the team’s work.
