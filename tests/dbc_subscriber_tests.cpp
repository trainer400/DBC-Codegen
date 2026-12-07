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

#include <array>
#include <stdexcept>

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
  REQUIRE(encoded_msg.has_value());
  subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_BE::id, encoded_msg->size(), encoded_msg->data(), 0);

  REQUIRE(msg_received);
}

TEST_CASE("test_subscriber_ignores_different_message_id") {
  dbc_utils::DBCSubscriber<dbc_codegen::TestCan> subscriber;

  bool le_msg_received = false;
  bool be_msg_received = false;

  std::function<void(const dbc_codegen::TestCan::TEST_CAN_LE &)> le_callback = [&](const dbc_codegen::TestCan::TEST_CAN_LE &) {
    le_msg_received = true;
  };

  std::function<void(const dbc_codegen::TestCan::TEST_CAN_BE &)> be_callback = [&](const dbc_codegen::TestCan::TEST_CAN_BE &) {
    be_msg_received = true;
  };

  subscriber.subscribeToMsg(le_callback);
  subscriber.subscribeToMsg(be_callback);

  auto encoded_msg = dbc_codegen::TestCan::fromTEST_CAN_BEToMsg(dbc_codegen::TestCan::TEST_CAN_BE{});
  REQUIRE(encoded_msg.has_value());
  subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_BE::id, encoded_msg->size(), encoded_msg->data(), 0);

  // Only one of the two callback has been called
  REQUIRE(be_msg_received);
  REQUIRE_FALSE(le_msg_received);
}

TEST_CASE("test_subscriber_ignores_null_data") {
  dbc_utils::DBCSubscriber<dbc_codegen::TestCan> subscriber;

  bool msg_received                                                       = false;
  std::function<void(const dbc_codegen::TestCan::TEST_CAN_BE &)> callback = [&](const dbc_codegen::TestCan::TEST_CAN_BE &) { msg_received = true; };
  subscriber.subscribeToMsg(callback);

  // Use a valid data length so the null pointer is the only reason to ignore the frame
  subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_BE::id, 8, nullptr, 0);

  REQUIRE_FALSE(msg_received);
}

TEST_CASE("test_subscriber_rejects_short_can_data") {
  dbc_utils::DBCSubscriber<dbc_codegen::TestCan> subscriber;

  bool msg_received                                                       = false;
  std::function<void(const dbc_codegen::TestCan::TEST_CAN_LE &)> callback = [&](const dbc_codegen::TestCan::TEST_CAN_LE &) { msg_received = true; };
  subscriber.subscribeToMsg(callback);

  auto encoded_msg = dbc_codegen::TestCan::fromTEST_CAN_LEToMsg(dbc_codegen::TestCan::TEST_CAN_LE{});
  REQUIRE(encoded_msg.has_value());

  // Every size below the required one is rejected
  for (uint32_t data_size = 0; data_size < dbc_codegen::TestCan::TEST_CAN_LE::encoded_data_size; data_size++) {
    CAPTURE(data_size);
    subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_LE::id, data_size, encoded_msg->data(), 0);
    REQUIRE_FALSE(msg_received);
  }

  subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_LE::id, dbc_codegen::TestCan::TEST_CAN_LE::encoded_data_size, encoded_msg->data(), 0);
  REQUIRE(msg_received);
}

TEST_CASE("test_subscriber_rejects_short_can_fd_data") {
  dbc_utils::DBCSubscriber<dbc_codegen::TestCan> subscriber;

  bool msg_received                                                                    = false;
  std::function<void(const dbc_codegen::TestCan::TEST_CAN_FD_DIRECT_FLOAT &)> callback = [&](const dbc_codegen::TestCan::TEST_CAN_FD_DIRECT_FLOAT &) {
    msg_received = true;
  };
  subscriber.subscribeToMsg(callback);

  auto encoded_msg = dbc_codegen::TestCan::fromTEST_CAN_FD_DIRECT_FLOATToMsgFd(dbc_codegen::TestCan::TEST_CAN_FD_DIRECT_FLOAT{});
  REQUIRE(encoded_msg.has_value());

  // Every size below the required one is rejected also for FD messages
  for (uint32_t data_size = 0; data_size < 32; data_size++) {
    CAPTURE(data_size);
    subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_FD_DIRECT_FLOAT::id, data_size, encoded_msg->data(), 0);
    REQUIRE_FALSE(msg_received);
  }

  subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_FD_DIRECT_FLOAT::id, 32, encoded_msg->data(), 0);
  REQUIRE(msg_received);
}

TEST_CASE("test_subscriber_sets_rx_timestamp") {
  dbc_utils::DBCSubscriber<dbc_codegen::TestCan> subscriber;

  uint64_t STAMP                                                          = 12345;
  uint64_t received_stamp                                                 = 0;
  std::function<void(const dbc_codegen::TestCan::TEST_CAN_BE &)> callback = [&](const dbc_codegen::TestCan::TEST_CAN_BE &msg) {
    received_stamp = msg.rx_timestamp;
  };
  subscriber.subscribeToMsg(callback);

  auto encoded_msg = dbc_codegen::TestCan::fromTEST_CAN_BEToMsg(dbc_codegen::TestCan::TEST_CAN_BE{});
  REQUIRE(encoded_msg.has_value());
  subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_BE::id, encoded_msg->size(), encoded_msg->data(), STAMP);

  REQUIRE(received_stamp == STAMP);
}

TEST_CASE("test_first_nonempty_subscription_receives_matching_frames") {
  dbc_utils::DBCSubscriber<dbc_codegen::TestCan> subscriber;

  int first = 0, second = 0;
  subscriber.subscribeToMsg<dbc_codegen::TestCan::TEST_CAN_LE>({});
  subscriber.subscribeToMsg<dbc_codegen::TestCan::TEST_CAN_LE>([&](const dbc_codegen::TestCan::TEST_CAN_LE &) { first++; });
  subscriber.subscribeToMsg<dbc_codegen::TestCan::TEST_CAN_LE>([&](const dbc_codegen::TestCan::TEST_CAN_LE &) { second++; });

  std::array<uint8_t, 8> wire{};
  subscriber.handleCANFrame(0x700, wire.size(), wire.data(), 0);

  REQUIRE(first == 0);
  
  subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_LE::id, wire.size(), wire.data(), 0);
  
  REQUIRE(first == 1);
  REQUIRE(second == 0);
}

TEST_CASE("test_callback_exceptions_allow subsequent_frame_delivery") {
  dbc_utils::DBCSubscriber<dbc_codegen::TestCan> subscriber;

  int calls = 0;
  subscriber.subscribeToMsg<dbc_codegen::TestCan::TEST_CAN_LE>([&](const dbc_codegen::TestCan::TEST_CAN_LE &) {
    calls++;

    // Throw exceptions that must be intercepted by the subscriber module
    if (calls == 1)
      throw std::runtime_error("first delivery");
    if (calls == 2)
      throw 2;
  });

  std::array<uint8_t, 8> wire{};
  for (int i = 0; i < 3; i++)
    REQUIRE_NOTHROW(subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_LE::id, wire.size(), wire.data(), 0));

  REQUIRE(calls == 3);
}
