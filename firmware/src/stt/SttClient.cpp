#include "stt/SttClient.h"

#include "diag/Log.h"

namespace {
constexpr const char *kInfoPath = "/api/v1/info";
constexpr const char *kTranscribePath = "/api/v1/transcribe";
}  // namespace

bool SttClient::prepare(HTTPClient &http, const String &path, uint16_t timeoutMs) {
  http.setConnectTimeout(connectTimeoutMs_);
  http.setTimeout(timeoutMs);
  http.setReuse(false);

  String url(serverUrl_);
  if (url.endsWith("/")) url.remove(url.length() - 1);
  url += path;
  if (!http.begin(url)) {
    LOGF("server", "ERROR: SERVER_URL is not a valid address: %s", serverUrl_);
    return false;
  }
  http.addHeader("Authorization", String("Bearer ") + token_);
  return true;
}

bool SttClient::readReply(HTTPClient &http, int status, JsonDocument &reply) {
  if (status == HTTPC_ERROR_READ_TIMEOUT) {
    LOGF("server", "ERROR: no reply in time");
    return false;
  }
  if (status <= 0) {
    LOGF("server", "ERROR: cannot reach %s (%s)", serverUrl_,
         HTTPClient::errorToString(status).c_str());
    LOGF("server",
         "check: server running (without --host 127.0.0.1), SERVER_URL matches its LAN IP, "
         "firewall rule added, same network");
    return false;
  }
  if (http.getSize() > maxReplyBytes_) {
    LOGF("server", "ERROR: reply is too large (%d bytes)", http.getSize());
    return false;
  }
  const DeserializationError parseError = deserializeJson(reply, http.getString());
  if (status != HTTP_CODE_OK) {
    LOGF("server", "ERROR: HTTP %d %s: %s", status, reply["error"]["code"] | "?",
         reply["error"]["message"] | "no details");
    if (status == HTTP_CODE_UNAUTHORIZED) {
      LOGF("server", "check: SERVER_TOKEN must equal APP_TOKEN in server/.env");
    }
    return false;
  }
  if (parseError) {
    LOGF("server", "ERROR: unreadable reply (%s)", parseError.c_str());
    return false;
  }
  return true;
}

bool SttClient::checkServer(ServiceList &services) {
  serverName_ = serviceName_ = currency_ = "";
  HTTPClient http;
  if (!prepare(http, kInfoPath, infoTimeoutMs_)) return false;
  JsonDocument reply;
  const bool ok = readReply(http, http.GET(), reply);
  if (ok) {
    serverName_ = reply["machine"] | "?";
    serviceName_ = reply["stt"]["label"] | "";
    currency_ = reply["stt"]["currency"] | "";
    cleanupDefault_ = reply["refine"]["default"] | "";
    LOGF("server", "reached %s on \"%s\", provider %s", serverUrl_, serverName_.c_str(),
         reply["stt"]["provider"] | "?");
    services.clear();
    services.setDefault(reply["stt"]["provider"] | "");
    for (JsonObject choice : reply["stt"]["choices"].as<JsonArray>()) {
      services.add(choice["id"] | "", choice["label"] | "", choice["currency"] | "");
      LOGF("server", "offers %s", choice["id"] | "?");
    }
    if (services.missing()) {
      LOGF("server", "WARNING: it does not offer the chosen service, %s", services.chosenId());
    }
  }
  http.end();
  return ok;
}

bool SttClient::transcribeFile(AudioFileSource &source, String &text) {
  if (!source.open()) return false;

  HTTPClient http;
  String path(kTranscribePath);
  if (service_.length() > 0) path += "?provider=" + service_;
  bool ok = prepare(http, path, replyTimeoutMs_);
  if (ok) {
    http.addHeader("Content-Type", source.contentType());
    const size_t size = source.size();
    LOGF("server", "uploading %u bytes", static_cast<unsigned>(size));
    const uint32_t startedAt = millis();
    // HTTPClient copies the stream in small blocks, so the file is never held in RAM.
    const int status = http.sendRequest("POST", &source.stream(), size);

    JsonDocument reply;
    ok = readReply(http, status, reply);
    if (ok) {
      if (usageHandler_) {
        usageHandler_(reply["cost"]["currency"] | "", reply["cost"]["amount"] | 0.0);
      }
      const char *transcript = reply["text"];
      if (transcript == nullptr) {
        LOGF("server", "ERROR: reply has no text field");
        ok = false;
      } else {
        text = transcript;
        LOGF("server", "reply after %lu ms (server processing %ld ms)",
             static_cast<unsigned long>(millis() - startedAt), reply["processing_ms"] | -1L);
      }
    }
    http.end();
  }
  source.close();
  return ok;
}
