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

  SttStream(const char *serverUrl, const char *token, uint32_t connectTimeoutMs,
            uint32_t replyTimeoutMs)
      : serverUrl_(serverUrl),
        token_(token),
        connectTimeoutMs_(connectTimeoutMs),
        replyTimeoutMs_(replyTimeoutMs) {}

  void onTranscript(TranscriptHandler handler) { handler_ = handler; }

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
  // True if the last attempt to connect got no answer.
  bool unreachable() const { return unreachable_; }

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
  String serverName_;
  bool unreachable_ = false;
};
