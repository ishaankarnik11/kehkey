// Phase 2: on each press and release, upload a stored recording and type the
// transcript.
#pragma once

#include "audio/AudioFileSource.h"
#include "input/Button.h"
#include "net/WifiLink.h"
#include "output/TextOutput.h"
#include "stt/SttClient.h"

class FileUploadMode {
 public:
  FileUploadMode(WifiLink &wifi, SttClient &stt, AudioFileSource &source, TextOutput &output,
                 bool addTrailingSpace)
      : wifi_(wifi),
        stt_(stt),
        source_(source),
        output_(output),
        addTrailingSpace_(addTrailingSpace) {}

  void handle(ButtonEvent event);

 private:
  void run();

  WifiLink &wifi_;
  SttClient &stt_;
  AudioFileSource &source_;
  TextOutput &output_;
  const bool addTrailingSpace_;
  bool pressed_ = false;
};
