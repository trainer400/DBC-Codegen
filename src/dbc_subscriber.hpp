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
concept CodegenClassType = requires(uint8_t *data) {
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
  template <TypeWithID Msg> void SubscribeToMsg(std::function<void(const Msg &)> callback);

  /**
   * @brief Method that ultimately decodes the CAN/CANFd frame and calls
   * the respective callback if present
   */
  void HandleCANFrame(uint32_t id, uint32_t data_size, uint8_t *data, uint64_t stamp);

private:
  // Callback function map + mutex
  std::map<uint32_t, std::function<void(uint32_t, uint8_t *, uint64_t)>> callback_map_;
  std::mutex callback_mutex_;
};

template <CodegenClassType CodegenClass>
DBCSubscriber<CodegenClass>::DBCSubscriber()
    : callback_map_{} {}

template <CodegenClassType CodegenClass>
template <TypeWithID Msg>
void DBCSubscriber<CodegenClass>::SubscribeToMsg(std::function<void(const Msg &)> callback) {
  // Lock the subscription mutex to add the subscription callback
  std::lock_guard<std::mutex> l(callback_mutex_);

  // If callback is not valid, terminate
  if (!callback)
    return;

  // If subscription already present, terminate
  if (callback_map_.find(Msg::id) != callback_map_.end())
    return;

  // Add the new callback to the map
  callback_map_.insert({ Msg::id, [=](uint32_t data_size, uint8_t *data, uint64_t stamp) {
                          // Avoid mismatch between the actual buffer data size and
                          // the Msg expected one. This way a potential buffer overflow is avoided
                          if (data_size < Msg::encoded_data_size)
                            return;

                          // Decode the CAN data with the codegen. The template keyword
                          // tells the compiler that this static member is a templated function
                          // and to not threat the <Msg> as < the math operator
                          Msg result          = CodegenClass::template decodeFromMsg<Msg>(data);
                          result.rx_timestamp = stamp;

                          // Call the parameter callback
                          callback(result);
                        } });
}

template <CodegenClassType CodegenClass>
void DBCSubscriber<CodegenClass>::HandleCANFrame(uint32_t id, uint32_t data_size, uint8_t *data, uint64_t stamp) {
  // Create the actual callback to launch
  std::function<void(uint32_t, uint8_t *, uint64_t)> callback;

  // Lock the map mutex and verify that the callback function exists
  {
    std::lock_guard<std::mutex> l(callback_mutex_);

    // Check if the callback if the user is subscribed to this message id
    auto callback_map_entry = callback_map_.find(id);
    if (callback_map_entry == callback_map_.end())
      return;

    // Copy the callback to avoid race conditions while calling the function
    callback = callback_map_entry->second;
  }

  // Call the user callback outside of mutex lock to avoid potential deadlocks and
  // to avoid locking the mutex for too much time
  try {
    callback(data_size, data, stamp);
  } catch (std::exception &e) {
    std::cerr << "[DBCSubscriber] The user callback on CAN message ID(" << id << ") threw the following exception: " << e.what() << std::endl;
  } catch (...) {
    std::cerr << "[DBCSubscriber] The user callback on CAN message ID(" << id << ") threw an exception!" << std::endl;
  }
}

} // namespace dbc_utils
