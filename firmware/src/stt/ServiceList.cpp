#include "stt/ServiceList.h"

#include <string.h>

namespace {

// Ids go into a web address, so only plain characters are accepted. An id that
// does not fit is refused rather than shortened, or it would never match.
bool usableId(const char *id) {
  const size_t length = strlen(id);
  if (length > ServiceList::kIdLength) return false;
  for (size_t i = 0; i < length; ++i) {
    const char c = id[i];
    const bool plain = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                       (c >= '0' && c <= '9') || c == '_' || c == '-';
    if (!plain) return false;
  }
  return true;
}

void copy(char *to, size_t size, const char *from) {
  strncpy(to, from, size - 1);
  to[size - 1] = '\0';
}

}  // namespace

void ServiceList::clear() {
  count_ = 0;
  default_[0] = '\0';
}

void ServiceList::add(const char *id, const char *label, const char *currency) {
  if (count_ >= kMax || id[0] == '\0' || !usableId(id)) return;
  Service &service = services_[count_++];
  copy(service.id, sizeof(service.id), id);
  copy(service.label, sizeof(service.label), label[0] != '\0' ? label : id);
  copy(service.currency, sizeof(service.currency), currency);
}

void ServiceList::setDefault(const char *id) {
  if (usableId(id)) copy(default_, sizeof(default_), id);
}

bool ServiceList::choose(const char *id) {
  if (!usableId(id)) return false;
  copy(chosen_, sizeof(chosen_), id);
  return true;
}

const ServiceList::Service *ServiceList::find(const char *id) const {
  for (uint8_t i = 0; i < count_; ++i) {
    if (strcmp(services_[i].id, id) == 0) return &services_[i];
  }
  return nullptr;
}

const ServiceList::Service *ServiceList::current() const {
  return find(chosen_[0] != '\0' ? chosen_ : default_);
}

bool ServiceList::missing() const {
  return count_ > 0 && chosen_[0] != '\0' && find(chosen_) == nullptr;
}
