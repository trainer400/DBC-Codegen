#include <dbc_utils/dbc_subscriber.hpp>
#include "dbc_codegen/test_can.hpp"

#include <iostream>

void decodeTestMsg(const dbc_codegen::TestCan::TEST_CAN_FD_GENERAL_PURPOSE &msg) {
  std::cout << "Used the dbc subscriber class to decode the TEST_CAN_FD_GENERAL_PURPOSE message\n"
            << std::boolalpha << "rx_timestamp = " << msg.rx_timestamp << '\n'
            << "FIELD_1_FLOAT = " << msg.FIELD_1_FLOAT << '\n'
            << "FIELD_2_BOOL = " << msg.FIELD_2_BOOL << '\n'
            << "FIELD_3_DOUBLE = " << msg.FIELD_3_DOUBLE << '\n'
            << "FIELD_4_SIGNED_INT = " << msg.FIELD_4_SIGNED_INT << '\n'
            << "FIELD_5_SIGNED_INT2 = " << msg.FIELD_5_SIGNED_INT2 << '\n'
            << "FIELD_6_SIGNED_INT_60 = " << msg.FIELD_6_SIGNED_INT_60 << '\n'
            << "FIELD_7_SIGNED_INT_60_LE = " << msg.FIELD_7_SIGNED_INT_60_LE << '\n'
            << "FIELD_8_SIGNED_INT_59_BE = " << msg.FIELD_8_SIGNED_INT_59_BE << '\n'
            << "FIELD_9_BOOL = " << msg.FIELD_9_BOOL << '\n';
}

int main() {
  // Create the subscriber object
  dbc_utils::DBCSubscriber<dbc_codegen::TestCan> subscriber;

  // Subscribe to the message type
  subscriber.subscribeToMsg<dbc_codegen::TestCan::TEST_CAN_FD_GENERAL_PURPOSE>(&decodeTestMsg);

  // Simulate an incoming CAN FD frame using the generated encoder
  dbc_codegen::TestCan::TEST_CAN_FD_GENERAL_PURPOSE sample{
    .FIELD_1_FLOAT            = 12.5,
    .FIELD_2_BOOL             = true,
    .FIELD_3_DOUBLE           = 17.5,
    .FIELD_4_SIGNED_INT       = 42,
    .FIELD_5_SIGNED_INT2      = -8,
    .FIELD_6_SIGNED_INT_60    = -600,
    .FIELD_7_SIGNED_INT_60_LE = 700,
    .FIELD_8_SIGNED_INT_59_BE = -800,
    .FIELD_9_BOOL             = false,
  };

  // Generate the encoded message
  auto encoded_msg = dbc_codegen::TestCan::fromTEST_CAN_FD_GENERAL_PURPOSEToMsgFd(sample);

  // Encoding may generate errors
  if (!encoded_msg) {
    std::cerr << "Could not encode the sample CAN FD frame\n";
    return 1;
  }

  // Handle the encoded message with the subscriber function
  subscriber.handleCANFrame(dbc_codegen::TestCan::TEST_CAN_FD_GENERAL_PURPOSE::id, encoded_msg->size(), encoded_msg->data(), 123456);
}
