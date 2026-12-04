#include "stt/SttStream.h"

#include <ArduinoJson.h>

#include "app_config.h"
#include "diag/Log.h"

namespace {

constexpr const char *kStreamPath = "/api/v1/transcribe/stream";
constexpr const char *kStartMessage =
    "{\"type\":\"start\",\"sample_rate\":16000,\"channels\":1,\"format\":\"pcm_s16le\"}";
constexpr const char *kStopMessage = "{\"type\":\"stop\"}";

// Splits "http://host:port" into its parts. TLS is not set up yet.
bool parseHttpUrl(const char *url, String &host, uint16_t &port) {
  String rest(url);
  if (!rest.startsWith("http://")) return false;
  rest.remove(0, strlen("http://"));
  const int slash = rest.indexOf('/');
  if (slash >= 0) rest.remove(slash);
  port = 80;
  const int colon = rest.indexOf(':');
  if (colon >= 0) {
    port = static_cast<uint16_t>(rest.substring(colon + 1).toInt());
    rest.remove(colon);
  }
  host = rest;
  return host.length() > 0 && port > 0;
}

}  // namespace

bool SttStream::open() {
  String host;
  uint16_t port = 0;
  if (!parseHttpUrl(serverUrl_, host, port)) {
    LOGF("stream", "ERROR: SERVER_URL must look like http://host:port, got %s", serverUrl_);
    return false;
  }

  socket_.onEvent([this](WStype_t type, uint8_t *payload, size_t length) {
    onEvent(type, payload, length);
  });
  const String authorization = String("Authorization: Bearer ") + token_;
  socket_.setExtraHeaders(authorization.c_str());

  state_ = State::Connecting;
  serviceRefused_ = modeRefused_ = cleanupRefused_ = false;
  waitingSince_ = millis();
  String path(kStreamPath);
  if (service_.length() > 0) path += "?provider=" + service_;
  if (dictation_) {
    path += String(service_.length() > 0 ? "&" : "?") + "mode=dictation";
    if (config::kTypeNewLines) path += "&newlines=1";
    if (cleanup_.length() > 0) path += "&refine=" + cleanup_;
  }
  socket_.begin(host.c_str(), port, path.c_str(), "");
  return true;
}

bool SttStream::active() const {
  return state_ == State::Connecting || state_ == State::Ready || state_ == State::Finishing;
}

void SttStream::poll() {
  // Never run the socket when idle or finished: it would reconnect by itself.
  if (!active()) return;
  socket_.loop();

  const uint32_t waited = millis() - waitingSince_;
  if (state_ == State::Connecting && waited > connectTimeoutMs_) {
    fail("no answer from the server");
  } else if (state_ == State::Finishing && waited > replyTimeoutMs_) {
    fail("the server did not finish the transcript in time");
  }
}

bool SttStream::send(uint8_t *frame, size_t length) {
  return state_ == State::Ready && socket_.sendBIN(frame, length, true);
}

bool SttStream::finish() {
  if (state_ != State::Ready || !socket_.sendTXT(kStopMessage)) return false;
  state_ = State::Finishing;
  waitingSince_ = millis();
  return true;
}

void SttStream::close() {
  state_ = State::Idle;  // first, so the disconnect event is not an error
  socket_.disconnect();
}

void SttStream::onEvent(WStype_t type, uint8_t *payload, size_t length) {
  switch (type) {
    case WStype_CONNECTED:
      socket_.sendTXT(kStartMessage);
      break;
    case WStype_TEXT:
      onMessage(payload, length);
      break;
    case WStype_DISCONNECTED: {
      if (!active()) break;
      String reason;
      for (size_t i = 0; i < length; ++i) reason += static_cast<char>(payload[i]);
      LOGF("stream", "connection closed: %s", reason.length() ? reason.c_str() : "no reason");
      if (reason.indexOf("403") >= 0) {
        fail("rejected. SERVER_TOKEN must equal APP_TOKEN in server/.env");
      } else if (state_ == State::Connecting) {
        fail("cannot reach the server. Check it is running, SERVER_URL and the network");
      } else {
        fail("connection lost before the transcript finished");
      }
      break;
    }
    case WStype_ERROR:
      fail("WebSocket error");
      break;
    default:
      break;
  }
}

void SttStream::onMessage(const uint8_t *payload, size_t length) {
  if (!active()) return;
  JsonDocument message;
  if (deserializeJson(message, reinterpret_cast<const char *>(payload), length)) {
    fail("unreadable message from the server");
    return;
  }
  const char *type = message["type"] | "";

  if (strcmp(type, "ready") == 0 && state_ == State::Connecting) {
    // A server from before services could be chosen would silently use its
    // default, which might cost money. Refuse before any audio is sent.
    if (service_.length() > 0 && service_ != (message["provider"] | "")) {
      serviceRefused_ = true;
      unreachable_ = false;
      state_ = State::Failed;
      LOGF("stream", "ERROR: the server ignored the chosen service. Restart the server");
      return;
    }
    // An older server would send phrases while the recording still runs.
    if (dictation_ && strcmp(message["mode"] | "", "dictation") != 0) {
      modeRefused_ = true;
      unreachable_ = false;
      state_ = State::Failed;
      LOGF("stream", "ERROR: the server does not offer dictation. Restart the server");
      return;
    }
    if (dictation_) {
      serverCleanup_ = message["refine"] | "";
      // An older server would ignore the choice.
      if (cleanup_.length() > 0 && cleanup_ != serverCleanup_) {
        modeRefused_ = true;
        unreachable_ = false;
        state_ = State::Failed;
        LOGF("stream", "ERROR: the server ignored the cleanup level. Restart the server");
        return;
      }
      LOGF("stream", "cleanup: %s", serverCleanup_.length() ? serverCleanup_.c_str() : "unknown");
    }
    state_ = State::Ready;
    unreachable_ = false;
    serverName_ = message["machine"] | "?";
    serviceName_ = message["service"] | "";
    currency_ = message["currency"] | "";
    LOGF("stream", "server \"%s\" is ready, service %s", serverName_.c_str(),
         serviceName_.c_str());
  } else if (strcmp(type, "usage") == 0) {
    if (state_ == State::Finishing) waitingSince_ = millis();
    if (usageHandler_) usageHandler_(message["currency"] | "", message["amount"] | 0.0);
  } else if (strcmp(type, "transcript") == 0) {
    if (state_ == State::Finishing) waitingSince_ = millis();
    const char *text = message["text"] | "";
    if ((message["final"] | false) && *text != '\0' && handler_) handler_(text);
  } else if (strcmp(type, "done") == 0) {
    state_ = State::Done;
  } else if (strcmp(type, "error") == 0) {
    LOGF("stream", "server error %s: %s", message["code"] | "?", message["message"] | "?");
    if (strcmp(message["code"] | "", "unknown_provider") == 0) {
      serviceRefused_ = true;
      unreachable_ = false;
      state_ = State::Failed;  // the server answered, so it is not unreachable
      return;
    }
    if (strcmp(message["code"] | "", "unknown_refine") == 0) {
      cleanupRefused_ = true;
      unreachable_ = false;
      state_ = State::Failed;
      return;
    }
    fail("the server reported an error");
  }
}

void SttStream::fail(const char *reason) {
  if (!active()) return;
  if (state_ == State::Connecting) unreachable_ = true;
  state_ = State::Failed;
  LOGF("stream", "ERROR: %s", reason);
}
