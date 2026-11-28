// Where recognised text goes. Today a BLE keyboard; the mode logic only sees this.
#pragma once

class TextOutput {
 public:
  virtual ~TextOutput() = default;

  virtual bool ready() const = 0;
  // Types ASCII text. Returns false if it could not be delivered completely.
  virtual bool type(const char *text) = 0;
};
