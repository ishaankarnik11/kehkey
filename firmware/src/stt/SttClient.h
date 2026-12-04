// Talks to our server (see server/API.md). It knows nothing about which
// speech-to-text provider the server uses.
#pragma once

#include <Arduino.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>

#include <functional>

#include "audio/AudioFileSource.h"
#include "stt/ServiceList.h"

class SttClient {
 public:
  SttClient(const char *serverUrl, const char *token, uint16_t connectTimeoutMs,
            uint16_t replyTimeoutMs, uint16_t infoTimeoutMs, int maxReplyBytes)
      : serverUrl_(serverUrl),
        token_(token),
        connectTimeoutMs_(connectTimeoutMs),
        replyTimeoutMs_(replyTimeoutMs),
        infoTimeoutMs_(infoTimeoutMs),
        maxReplyBytes_(maxReplyBytes) {}

  // Logs which computer answered, or why none did. On success the list of
  // services is replaced with the server's.
  bool checkServer(ServiceList &services);
  // The service to ask for; "" leaves it to the server.
  void useService(const char *id) { service_ = id; }
  // The computer that answered checkServer(), its speech-to-text service and
  // that service's currency, or "".
  const String &serverName() const { return serverName_; }
  const String &serviceName() const { return serviceName_; }
  const String &currency() const { return currency_; }
  // The cleanup level the server uses when none is chosen, or "".
  const String &cleanupDefault() const { return cleanupDefault_; }
  // Called with the cost of each upload.
  void onUsage(std::function<void(const char *currency, double amount)> handler) {
    usageHandler_ = handler;
  }
  // Uploads the recording. On success `text` holds the transcript, which is
  // empty if there was no speech. Failures are logged, never returned as text.
  bool transcribeFile(AudioFileSource &source, String &text);

 private:
  bool prepare(HTTPClient &http, const String &path, uint16_t timeoutMs);
  bool readReply(HTTPClient &http, int status, JsonDocument &reply);

  const char *const serverUrl_;
  const char *const token_;
  const uint16_t connectTimeoutMs_;
  const uint16_t replyTimeoutMs_;
  const uint16_t infoTimeoutMs_;
  const int maxReplyBytes_;
  String service_;
  String serverName_;
  String serviceName_;
  String currency_;
  String cleanupDefault_;
  std::function<void(const char *currency, double amount)> usageHandler_;
};
