// The speech-to-text services the server offers and the one chosen on the
// device. API keys stay on the server: the device only names a service. Plain
// C++, so it can be tested on a computer.
#pragma once

#include <stddef.h>
#include <stdint.h>

class ServiceList {
 public:
  static constexpr uint8_t kMax = 4;
  static constexpr size_t kIdLength = 16;
  static constexpr size_t kLabelLength = 12;

  struct Service {
    char id[kIdLength + 1];
    char label[kLabelLength + 1];  // for the screen
    char currency[4];              // of its price, "" if free
  };

  // The server's list. Replaced as a whole.
  void clear();
  // Ignored if the id is unusable or the list is full.
  void add(const char *id, const char *label, const char *currency);
  void setDefault(const char *id);

  // "" means whatever the server uses by default. False if the id is too long.
  bool choose(const char *id);
  const char *chosenId() const { return chosen_; }

  uint8_t count() const { return count_; }
  const Service &at(uint8_t index) const { return services_[index < count_ ? index : 0]; }
  // The service recordings will use, or nullptr if that is not known.
  const Service *current() const;
  // True if the server's list is known and lacks the chosen service.
  bool missing() const;

 private:
  const Service *find(const char *id) const;

  Service services_[kMax] = {};
  uint8_t count_ = 0;
  char chosen_[kIdLength + 1] = {};
  char default_[kIdLength + 1] = {};
};
