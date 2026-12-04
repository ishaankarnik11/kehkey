#include "output/UsKeymap.h"

#include <string.h>

#include "app_config.h"

namespace {

// Keys that produce a symbol: HID usage, character, character with Shift.
struct SymbolKey {
  uint8_t usage;
  char plain;
  char shifted;
};

constexpr SymbolKey kSymbolKeys[] = {
    {0x1E, '1', '!'}, {0x1F, '2', '@'},  {0x20, '3', '#'},  {0x21, '4', '$'},
    {0x22, '5', '%'}, {0x23, '6', '^'},  {0x24, '7', '&'},  {0x25, '8', '*'},
    {0x26, '9', '('}, {0x27, '0', ')'},  {0x2C, ' ', ' '},  {0x2D, '-', '_'},
    {0x2E, '=', '+'}, {0x2F, '[', '{'},  {0x30, ']', '}'},  {0x31, '\\', '|'},
    {0x33, ';', ':'}, {0x34, '\'', '"'}, {0x35, '`', '~'},  {0x36, ',', '<'},
    {0x37, '.', '>'}, {0x38, '/', '?'},
};

constexpr uint8_t kUsageA = 0x04;
constexpr uint8_t kUsageEnter = 0x28;

}  // namespace

// Tab is left out on purpose, and the server sends a new line only when asked to:
// dictated text must never submit a form by accident.
KeyStroke usKeyStroke(char c) {
  if (c == '\n') {
    if (!config::kTypeNewLines) return {0, false};
    return {kUsageEnter, config::kNewLineWithShift};
  }
  if (c >= 'a' && c <= 'z') return {static_cast<uint8_t>(kUsageA + c - 'a'), false};
  if (c >= 'A' && c <= 'Z') return {static_cast<uint8_t>(kUsageA + c - 'A'), true};
  for (const SymbolKey &key : kSymbolKeys) {
    if (c == key.plain) return {key.usage, false};
    if (c == key.shifted) return {key.usage, true};
  }
  return {0, false};
}
