// MIT License

// Copyright (c) 2026 Matteo Pignataro
// Copyright (c) 2026 PoliMOVE Autonomous Racing Team

// Permission is hereby granted, free of charge, to any person obtaining a copy
// of this software and associated documentation files (the "Software"), to deal
// in the Software without restriction, including without limitation the rights
// to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
// copies of the Software, and to permit persons to whom the Software is
// furnished to do so, subject to the following conditions:

// The above copyright notice and this permission notice shall be included in all
// copies or substantial portions of the Software.

// THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
// IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
// FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
// AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
// LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
// OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
// SOFTWARE.

#pragma once

#include <concepts>
#include <cstdint>
#include <functional>
#include <iostream>
#include <map>
#include <mutex>

namespace dbc_utils {

/**
 * @brief The concept creates a type template which requires a static parameter which
 * is called ID. The ID field indicates the CAN message ID and it must be present for
 * decoding
 */
template <typename T>
concept TypeWithID = requires(T t) {
  { T::id } -> std::convertible_to<std::uint32_t>;
  { T::encoded_data_size } -> std::convertible_to<std::uint32_t>;
  { t.rx_timestamp } -> std::convertible_to<std::uint64_t>;
};

/**
 * @brief The concept creates a type template which requires the presence of decodeFromMsg
 * function which requires the uint8_t* data type. The T::template keyword tells the compiler
 * to expect decodeFromMsg a static templated function
 */
template <typename T>
concept CodegenClassType = requires(const uint8_t *data) {
  { T::template decodeFromMsg<int>(data) };
};

/**
 * @brief The DBCSubscriber class decodes can messages and notifies the final user with a callback
 * with the appropriate data structure. It relies on the implementation of a code
 * generated hpp from the DBC file. The codegen declares some commodities that the subscriber
 * uses to decode CAN frames
 *
 * @tparam CodegenClass Code generated class that the subscriber refers to (sort of a binding
 * to the specific code generated DBC class)
 */
template <CodegenClassType CodegenClass> class DBCSubscriber {
public:
  // Mutexes are not movable neither copyable
  DBCSubscriber(const DBCSubscriber &) = delete;
  DBCSubscriber(DBCSubscriber &&)      = delete;
  ~DBCSubscriber()                     = default;

  /**
   * @brief Constructor method
   */
  DBCSubscriber();

  /**
   * @brief The method subscribes the user to a specific message. When it arrives, the
   * passed callback function is called
   */
  template <TypeWithID Msg> void subscribeToMsg(std::function<void(const Msg &)> p_callback);

  /**
   * @brief Method that ultimately decodes the CAN/CANFd frame and calls
   * the respective callback if present
   *
   * @warning The generated decoder reads an eight-byte buffer minimum even when the message
   * defined in the DBC file has a shorter payload. Ensure to pass at least an 8 byte valid data ptr
   */
  void handleCANFrame(uint32_t p_id, uint32_t p_data_size, const uint8_t *p_data, uint64_t p_stamp);

private:
  // Callback function map + mutex
  std::map<uint32_t, std::function<void(uint32_t, const uint8_t *, uint64_t)>> m_callback_map;
  std::mutex m_callback_mutex;
};

template <CodegenClassType CodegenClass>
DBCSubscriber<CodegenClass>::DBCSubscriber()
    : m_callback_map{} {}

template <CodegenClassType CodegenClass>
template <TypeWithID Msg>
void DBCSubscriber<CodegenClass>::subscribeToMsg(std::function<void(const Msg &)> p_callback) {
  // Lock the subscription mutex to add the subscription callback
  std::lock_guard<std::mutex> l(m_callback_mutex);

  // If callback is not valid, terminate
  if (!p_callback)
    return;

  // If subscription already present, terminate
  if (m_callback_map.find(Msg::id) != m_callback_map.end())
    return;

  // Add the new callback to the map
  m_callback_map.insert({ Msg::id, [=](uint32_t data_size, const uint8_t *data, uint64_t stamp) {
                           // Dischard non valid pointers
                           if (data == nullptr)
                             return;

                           // Avoid mismatch between the actual buffer data size and
                           // the Msg expected one. This way a potential buffer overflow is avoided.
                           // Additionally enforce the minimum 8 bytes data size
                           if (data_size < std::max<uint32_t>(8, Msg::encoded_data_size))
                             return;

                           // Decode the CAN data with the codegen. The template keyword
                           // tells the compiler that this static member is a templated function
                           // and to not threat the <Msg> as < the math operator
                           Msg result          = CodegenClass::template decodeFromMsg<Msg>(data);
                           result.rx_timestamp = stamp;

                           // Call the parameter callback
                           p_callback(result);
                         } });
}

template <CodegenClassType CodegenClass>
void DBCSubscriber<CodegenClass>::handleCANFrame(uint32_t p_id, uint32_t p_data_size, const uint8_t *p_data, uint64_t p_stamp) {
  // Create the actual callback to launch
  std::function<void(uint32_t, const uint8_t *, uint64_t)> callback;

  // Lock the map mutex and verify that the callback function exists
  {
    std::lock_guard<std::mutex> l(m_callback_mutex);

    // Check if the callback if the user is subscribed to this message id
    auto m_callback_map_entr = m_callback_map.find(p_id);
    if (m_callback_map_entr == m_callback_map.end())
      return;

    // Copy the callback to avoid race conditions while calling the function
    callback = m_callback_map_entr->second;
  }

  // Call the user callback outside of mutex lock to avoid potential deadlocks and
  // to avoid locking the mutex for too much time
  try {
    callback(p_data_size, p_data, p_stamp);
  } catch (std::exception &e) {
    std::cerr << "[DBCSubscriber] The user callback on CAN message ID(" << p_id << ") threw the following exception: " << e.what() << std::endl;
  } catch (...) {
    std::cerr << "[DBCSubscriber] The user callback on CAN message ID(" << p_id << ") threw an exception!" << std::endl;
  }
}

} // namespace dbc_utils
