// What transcription has cost since the board started, as estimated by the
// server. Kept in memory only, so a restart begins again from zero.
#pragma once

#include <Arduino.h>

class CostMeter {
 public:
  // `currency` is a code such as "INR" or "USD". Empty means free.
  void add(const char *currency, double amount);
  // The total, at most 15 characters. `currency` is that of the service in use.
  String text(const String &currency) const;

 private:
  static constexpr size_t kCurrencies = 2;

  struct Total {
    char currency[4] = {};
    double amount = 0;
  };

  Total totals_[kCurrencies];
};
