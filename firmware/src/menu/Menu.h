// The on-screen menu: which view is showing, what is highlighted, and what the
// user asked for. It knows nothing about buttons, the display or Bluetooth, and
// is plain C++ so it can be tested on a computer.
#pragma once

#include <stdint.h>

class Menu {
 public:
  enum class View {
    Closed,
    List,
    Info,
    Bluetooth,
    Forget,
    Confirm,
    Pairing,
    Notice,
    Service,
    Mode,
    Cleanup
  };
  enum class Notice { Full, NotPaired };
  enum class Item {
    Info,
    Bluetooth,
    Service,
    Mode,
    Cleanup,
    Exit,
    Host,
    Choice,
    HoldToTalk,
    Dictation,
    CleanOff,
    CleanLight,
    CleanSmart,
    Pair,
    Forget,
    Back,
    Keep,
    Remove
  };

  // One selectable line. `slot` says which device a Host line is, or which
  // service a Choice line is.
  struct Entry {
    Item item;
    uint8_t slot;
  };

  // What the rest of the program has to do after an input.
  struct Action {
    // OpenService asks for a fresh list of services.
    enum class Type {
      None,
      SwitchHost,
      StartPairing,
      CancelPairing,
      ForgetHost,
      OpenService,
      ChooseService,
      ChooseMode,    // `slot` is 1 for dictation, 0 for hold to talk
      ChooseCleanup  // `slot` is the level, see stt/Cleanup.h
    };
    Type type;
    uint8_t slot;
  };

  static constexpr uint8_t kSlots = 3;
  static constexpr uint8_t kMaxServices = 4;
  static constexpr uint8_t kMaxEntries = kSlots + 3;
  static_assert(kMaxServices + 1 <= kMaxEntries, "the services must fit");
  static constexpr uint8_t kInfoPages = 2;
  // The text of a line that is not a saved device.
  static const char *itemName(Item item);

  explicit Menu(uint32_t timeoutMs) : timeoutMs_(timeoutMs) {}

  // Which slots hold a saved device, one bit each. Set before giving input.
  void setHosts(uint8_t usedMask);
  // How many speech-to-text services can be chosen.
  void setServices(uint8_t count);

  // Opens the menu, chooses the highlighted line, or leaves a view.
  Action select(uint32_t now);
  // Moves to the next line or page.
  void next(uint32_t now);
  // Goes up one level, closing the menu from the list.
  Action back(uint32_t now);
  // Closes the menu after a while without input, except in pairing mode.
  void poll(uint32_t now);
  // Pairing mode ended by itself.
  void pairingEnded(bool paired, uint32_t now);

  bool open() const { return view_ != View::Closed; }
  View view() const { return view_; }
  uint8_t count() const;
  Entry entry(uint8_t index) const;
  uint8_t selected() const { return selected_; }
  uint8_t infoPage() const { return infoPage_; }
  // The device the Confirm view is about.
  uint8_t subject() const { return subject_; }
  Notice notice() const { return notice_; }
  // True once after anything visible changed.
  bool takeChange();

 private:
  uint8_t entries(Entry (&out)[kMaxEntries]) const;
  // Shows a view with the line holding `highlight` selected, else the first.
  void show(View view, Item highlight);
  void show(View view) { show(view, Item::Info); }

  const uint32_t timeoutMs_;
  uint32_t inputAt_ = 0;
  View view_ = View::Closed;
  Notice notice_ = Notice::Full;
  uint8_t hosts_ = 0;
  uint8_t services_ = 0;
  uint8_t selected_ = 0;
  uint8_t infoPage_ = 0;
  uint8_t subject_ = 0;
  bool changed_ = false;
};
