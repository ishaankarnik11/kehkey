#include "stt/CostMeter.h"

#include "diag/Log.h"

namespace {

// Rupees to 2 places, others (dollars) to 4, since single phrases cost little.
String formatted(const char *currency, double amount) {
  if (strcmp(currency, "INR") == 0) return "Rs " + String(amount, 2);
  if (strcmp(currency, "USD") == 0) return "$" + String(amount, 4);
  return String(currency) + " " + String(amount, 2);
}

}  // namespace

void CostMeter::add(const char *currency, double amount) {
  if (currency[0] == '\0' || amount <= 0) return;
  for (Total &total : totals_) {
    if (total.currency[0] != '\0' && strncmp(total.currency, currency, 3) != 0) continue;
    strncpy(total.currency, currency, 3);
    total.amount += amount;
    LOGF("cost", "+%.4f %s, %.4f since start", amount, total.currency, total.amount);
    return;
  }
}

String CostMeter::text(const String &currency) const {
  // Two currencies appear only if the server changed service while running.
  if (totals_[1].currency[0] != '\0') {
    String both = formatted(totals_[0].currency, totals_[0].amount) + " " +
                  formatted(totals_[1].currency, totals_[1].amount);
    both.replace("Rs ", "Rs");
    return both;
  }
  if (totals_[0].currency[0] != '\0') {
    return formatted(totals_[0].currency, totals_[0].amount);
  }
  if (currency.length() > 0) return formatted(currency.c_str(), 0);
  return "free";
}
