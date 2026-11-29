// Talks to our server (see server/API.md). It knows nothing about which
// speech-to-text provider the server uses.
#pragma once

#include <Arduino.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>

#include "audio/AudioFileSource.h"

class SttClient {
 public:
  SttClient(const char *serverUrl, const char *token, uint16_t connectTimeoutMs,
            uint16_t replyTimeoutMs, int maxReplyBytes)
      : serverUrl_(serverUrl),
        token_(token),
        connectTimeoutMs_(connectTimeoutMs),
        replyTimeoutMs_(replyTimeoutMs),
        maxReplyBytes_(maxReplyBytes) {}

  // Logs which computer answered, or why none did.
  bool checkServer();
  // The computer that answered checkServer(), or "".
  const String &serverName() const { return serverName_; }
  // Uploads the recording. On success `text` holds the transcript, which is
  // empty if there was no speech. Failures are logged, never returned as text.
  bool transcribeFile(AudioFileSource &source, String &text);

 private:
  bool prepare(HTTPClient &http, const char *path);
  bool readReply(HTTPClient &http, int status, JsonDocument &reply);

  const char *const serverUrl_;
  const char *const token_;
  const uint16_t connectTimeoutMs_;
  const uint16_t replyTimeoutMs_;
  const int maxReplyBytes_;
  String serverName_;
};
