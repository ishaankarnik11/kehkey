#include "menu/Menu.h"

#include "stt/Cleanup.h"

namespace {
constexpr Menu::Action kNothing = {Menu::Action::Type::None, 0};
}  // namespace

const char *Menu::itemName(Item item) {
  switch (item) {
    case Item::Info:
      return "Info";
    case Item::Bluetooth:
      return "Bluetooth";
    case Item::Service:
      return "Service";
    case Item::Mode:
      return "Mode";
    case Item::Cleanup:
      return "Cleanup";
    case Item::CleanOff:
      return "Off";
    case Item::CleanLight:
      return "Light";
    case Item::CleanSmart:
      return "Smart";
    case Item::HoldToTalk:
      return "Hold to talk";
    case Item::Dictation:
      return "Dictation";
    case Item::Exit:
      return "Exit";
    case Item::Pair:
      return "Pair new";
    case Item::Forget:
      return "Forget";
    case Item::Back:
      return "Back";
    case Item::Keep:
      return "No, keep it";
    case Item::Remove:
      return "Yes, forget";
    case Item::Host:
    case Item::Choice:
      break;
  }
  return "";
}

uint8_t Menu::entries(Entry (&out)[kMaxEntries]) const {
  uint8_t n = 0;
  const auto add = [&](Item item, uint8_t slot) {
    out[n].item = item;
    out[n].slot = slot;
    ++n;
  };
  const auto addHosts = [&]() {
    for (uint8_t slot = 0; slot < kSlots; ++slot) {
      if (hosts_ & (1 << slot)) add(Item::Host, slot);
    }
  };

  switch (view_) {
    case View::List:
      add(Item::Info, 0);
      add(Item::Bluetooth, 0);
      add(Item::Service, 0);
      add(Item::Mode, 0);
      add(Item::Cleanup, 0);
      add(Item::Exit, 0);
      break;
    case View::Bluetooth:
      addHosts();
      add(Item::Pair, 0);
      if (hosts_ != 0) add(Item::Forget, 0);
      add(Item::Back, 0);
      break;
    case View::Forget:
      addHosts();
      add(Item::Back, 0);
      break;
    case View::Service:
      for (uint8_t i = 0; i < services_; ++i) add(Item::Choice, i);
      add(Item::Back, 0);
      break;
    case View::Mode:
      add(Item::HoldToTalk, 0);
      add(Item::Dictation, 0);
      add(Item::Back, 0);
      break;
    case View::Cleanup:
      add(Item::CleanOff, cleanup::kOff);
      add(Item::CleanLight, cleanup::kLight);
      add(Item::CleanSmart, cleanup::kSmart);
      add(Item::Back, 0);
      break;
    case View::Confirm:
      add(Item::Keep, 0);
      add(Item::Remove, 0);
      break;
    default:
      break;
  }
  return n;
}

uint8_t Menu::count() const {
  Entry list[kMaxEntries];
  return entries(list);
}

Menu::Entry Menu::entry(uint8_t index) const {
  Entry list[kMaxEntries] = {};
  entries(list);
  return list[index < kMaxEntries ? index : 0];
}

void Menu::setHosts(uint8_t usedMask) {
  if (usedMask == hosts_) return;
  hosts_ = usedMask;
  if (selected_ >= count()) selected_ = 0;
  changed_ = true;
}

void Menu::setServices(uint8_t count) {
  if (count > kMaxServices) count = kMaxServices;
  if (count == services_) return;
  services_ = count;
  if (selected_ >= this->count()) selected_ = 0;
  changed_ = true;
}

void Menu::show(View view, Item highlight) {
  view_ = view;
  selected_ = 0;
  Entry list[kMaxEntries];
  const uint8_t n = entries(list);
  for (uint8_t i = 0; i < n; ++i) {
    if (list[i].item == highlight) {
      selected_ = i;
      break;
    }
  }
  changed_ = true;
}

Menu::Action Menu::select(uint32_t now) {
  inputAt_ = now;
  switch (view_) {
    case View::Closed:
      show(View::List);
      return kNothing;
    case View::Pairing:
      show(View::Bluetooth, Item::Pair);
      return {Action::Type::CancelPairing, 0};
    case View::Info:
    case View::Notice:
      return back(now);
    default:
      break;
  }

  const Entry chosen = entry(selected_);
  switch (chosen.item) {
    case Item::Info:
      infoPage_ = 0;
      show(View::Info);
      break;
    case Item::Bluetooth:
      show(View::Bluetooth);
      break;
    case Item::Service:
      show(View::Service);
      return {Action::Type::OpenService, 0};
    case Item::Choice:
      show(View::Closed);  // the status screen shows the service
      return {Action::Type::ChooseService, chosen.slot};
    case Item::Mode:
      show(View::Mode);
      break;
    case Item::HoldToTalk:
    case Item::Dictation:
      show(View::Closed);  // the status screen shows how to talk
      return {Action::Type::ChooseMode,
              static_cast<uint8_t>(chosen.item == Item::Dictation ? 1 : 0)};
    case Item::Cleanup:
      show(View::Cleanup);
      break;
    case Item::CleanOff:
    case Item::CleanLight:
    case Item::CleanSmart:
      show(View::Closed);  // the status screen shows the level
      return {Action::Type::ChooseCleanup, chosen.slot};
    case Item::Exit:
      show(View::Closed);
      break;
    case Item::Host:
      if (view_ == View::Forget) {
        subject_ = chosen.slot;
        show(View::Confirm, Item::Keep);
        break;
      }
      show(View::Closed);  // the status screen shows the connection
      return {Action::Type::SwitchHost, chosen.slot};
    case Item::Pair:
      if (hosts_ == (1 << kSlots) - 1) {
        notice_ = Notice::Full;
        show(View::Notice);
        break;
      }
      show(View::Pairing);
      return {Action::Type::StartPairing, 0};
    case Item::Forget:
      show(View::Forget);
      break;
    case Item::Back:
      return back(now);
    case Item::Keep:
      show(View::Forget);
      break;
    case Item::Remove:
      show(View::Bluetooth);
      return {Action::Type::ForgetHost, subject_};
  }
  return kNothing;
}

void Menu::next(uint32_t now) {
  if (!open()) return;
  inputAt_ = now;
  if (view_ == View::Info) {
    infoPage_ = (infoPage_ + 1) % kInfoPages;
    changed_ = true;
  } else if (count() > 0) {
    selected_ = (selected_ + 1) % count();
    changed_ = true;
  }
}

Menu::Action Menu::back(uint32_t now) {
  if (!open()) return kNothing;
  inputAt_ = now;
  switch (view_) {
    case View::Info:
      show(View::List, Item::Info);
      break;
    case View::Bluetooth:
      show(View::List, Item::Bluetooth);
      break;
    case View::Service:
      show(View::List, Item::Service);
      break;
    case View::Mode:
      show(View::List, Item::Mode);
      break;
    case View::Cleanup:
      show(View::List, Item::Cleanup);
      break;
    case View::Forget:
      show(View::Bluetooth, Item::Forget);
      break;
    case View::Confirm:
      show(View::Forget);
      break;
    case View::Notice:
      show(View::Bluetooth, Item::Pair);
      break;
    case View::Pairing:
      show(View::Bluetooth, Item::Pair);
      return {Action::Type::CancelPairing, 0};
    default:
      show(View::Closed);
      break;
  }
  return kNothing;
}

void Menu::poll(uint32_t now) {
  if (open() && view_ != View::Pairing && now - inputAt_ >= timeoutMs_) show(View::Closed);
}

void Menu::pairingEnded(bool paired, uint32_t now) {
  if (view_ != View::Pairing) return;
  inputAt_ = now;
  if (paired) {
    show(View::Closed);
  } else {
    notice_ = Notice::NotPaired;
    show(View::Notice);
  }
}

bool Menu::takeChange() {
  const bool changed = changed_;
  changed_ = false;
  return changed;
}
