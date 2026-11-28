#include "modes/FileUploadMode.h"

#include "diag/Log.h"

void FileUploadMode::handle(ButtonEvent event) {
  if (event == ButtonEvent::Pressed) {
    LOGF("button", "pressed");
    pressed_ = true;
    return;
  }
  if (event != ButtonEvent::Released) return;

  LOGF("button", "released");
  // Ignore the release of a button that was already held at start-up.
  if (!pressed_) return;
  pressed_ = false;
  run();
}

void FileUploadMode::run() {
  if (!wifi_.connected()) {
    LOGF("mode", "not uploading: Wi-Fi is not connected");
    return;
  }

  logHeap("before upload");
  String text;
  const bool ok = stt_.transcribeFile(source_, text);
  logHeap("after upload");
  if (!ok) return;  // already logged; nothing is typed

  if (text.length() == 0) {
    LOGF("mode", "no speech recognised, nothing to type");
    return;
  }
  LOGF("mode", "transcript: \"%s\"", text.c_str());
  if (addTrailingSpace_) text += ' ';
  // The output logs the reason if it cannot type. Nothing is queued for later.
  if (output_.type(text.c_str())) {
    LOGF("mode", "typed");
    logHeap("after typing");
  }
}
