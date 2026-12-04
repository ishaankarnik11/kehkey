// One streaming transcription over a WebSocket (see server/API.md). Audio goes
// out, final phrase transcripts come back. Knows nothing about the provider.
#pragma once

#include <Arduino.h>
#include <WebSocketsClient.h>

#include <functional>

class SttStream {
 public:
  // Free bytes the caller leaves before the audio in each frame, so the header
  // and audio can be sent in one write.
  static constexpr size_t kHeadroom = WEBSOCKETS_MAX_HEADER_SIZE;

  enum class State { Idle, Connecting, Ready, Finishing, Done, Failed };
  using TranscriptHandler = std::function<void(const char *text)>;
  // The server's estimate of what some of the audio cost.
  using UsageHandler = std::function<void(const char *currency, double amount)>;

  SttStream(const char *serverUrl, const char *token, uint32_t connectTimeoutMs,
            uint32_t replyTimeoutMs)
      : serverUrl_(serverUrl),
        token_(token),
        connectTimeoutMs_(connectTimeoutMs),
        replyTimeoutMs_(replyTimeoutMs) {}

  void onTranscript(TranscriptHandler handler) { handler_ = handler; }
  void onUsage(UsageHandler handler) { usageHandler_ = handler; }

  // The service to ask for; "" leaves it to the server.
  void useService(const char *id) { service_ = id; }
  // Ask for the whole text at the end, instead of each phrase as it is ready.
  void useDictation(bool dictation) {
    dictation_ = dictation;
    modeRefused_ = false;
  }
  // How much the server should clean up a dictation; "" leaves it to the server.
  void useCleanup(const char *id) {
    cleanup_ = id;
    serverCleanup_ = "";
    cleanupRefused_ = modeRefused_ = false;
  }
  // Starts connecting. Call poll() until the state is Ready or Failed.
  bool open();
  // Call often while open: receives messages and checks timeouts.
  void poll();
  // `frame` holds kHeadroom free bytes followed by `length` bytes of audio.
  // The contents may be changed.
  bool send(uint8_t *frame, size_t length);
  // No more audio: ask the server for the remaining transcripts.
  bool finish();
  void close();

  State state() const { return state_; }
  // The computer that answered the last stream, or "".
  const String &serverName() const { return serverName_; }
  // The speech-to-text service of the last stream and its currency, or "".
  const String &serviceName() const { return serviceName_; }
  const String &currency() const { return currency_; }
  // True if the last attempt to connect got no answer.
  bool unreachable() const { return unreachable_; }
  // True if the server would not use the chosen service for the last stream.
  bool serviceRefused() const { return serviceRefused_; }
  // True if the server did not offer dictation for the last stream.
  bool modeRefused() const { return modeRefused_; }
  // The chosen cleanup level, or "".
  const String &cleanup() const { return cleanup_; }
  // The level the server used for the last dictation, or "".
  const String &serverCleanup() const { return serverCleanup_; }
  // True if the server does not offer the chosen level.
  bool cleanupRefused() const { return cleanupRefused_; }
  // Forgets what the last stream said about the service, after a new choice.
  void forgetService() {
    serviceName_ = currency_ = "";
    serviceRefused_ = false;
  }

 private:
  void onEvent(WStype_t type, uint8_t *payload, size_t length);
  void onMessage(const uint8_t *payload, size_t length);
  void fail(const char *reason);
  bool active() const;

  const char *const serverUrl_;
  const char *const token_;
  const uint32_t connectTimeoutMs_;
  const uint32_t replyTimeoutMs_;
  TranscriptHandler handler_;
  WebSocketsClient socket_;
  State state_ = State::Idle;
  uint32_t waitingSince_ = 0;
  UsageHandler usageHandler_;
  String serverName_;
  String serviceName_;
  String currency_;
  bool unreachable_ = false;
  bool serviceRefused_ = false;
  bool modeRefused_ = false;
  bool dictation_ = false;
  bool cleanupRefused_ = false;
  String service_;
  String cleanup_;
  String serverCleanup_;
};
