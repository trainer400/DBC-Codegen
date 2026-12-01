// MIT License
//
// Copyright (c) 2026 Matteo Pignataro
// Copyright (c) 2026 PoliMOVE Autonomous Racing Team
//
// Permission is hereby granted, free of charge, to any person obtaining a copy
// of this software and associated documentation files (the "Software"), to deal
// in the Software without restriction, including without limitation the rights
// to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
// copies of the Software, and to permit persons to whom the Software is
// furnished to do so, subject to the following conditions:
//
// The above copyright notice and this permission notice shall be included in all
// copies or substantial portions of the Software.
//
// THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
// IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
// FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
// AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
// LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
// OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
// SOFTWARE.

#include <catch2/catch_session.hpp>
#include <catch2/catch_test_macros.hpp>

#include <dbc_codegen/test_can.hpp>
#include <dbc_utils/dbc_subscriber.hpp>

TEST_CASE("test_subscriber_nominal") {
  // Create the subscriber object
  dbc_utils::DBCSubscriber<dbc_codegen::TestCan> subscriber;

  // The callback sets the message as received from the dbc subscriber
  bool msg_received                                                       = false;
  std::function<void(const dbc_codegen::TestCan::TEST_CAN_BE &)> callback = [&](const dbc_codegen::TestCan::TEST_CAN_BE &t_msg) {
    msg_received = true;
  };

  // Subscribe to a message type
  subscriber.subscribeToMsg(callback);

  // Encode and decode the message
  auto encoded_msg = dbc_codegen::TestCan::fromTEST_CAN_BEToMsg(dbc_codegen::TestCan::TEST_CAN_BE{});
  subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_BE::id, encoded_msg->size(), encoded_msg->data(), 0);

  REQUIRE(msg_received);
}
