// Copy this file to secrets.h (ignored by git) and fill in real values there.
// Do not put real values in this example file.
#pragma once

// 2.4 GHz network only. The name must match exactly. Phone hotspot names often
// contain a curly apostrophe (as in an "iPhone" name): copy and paste it
// instead of typing a straight one. Escape " and \ with a backslash.
#define WIFI_SSID "your-network-name"
#define WIFI_PASSWORD "your-wifi-password"

// The computer running the server: the "LAN IP" it prints at start. This
// changes when you move to another computer or network.
#define SERVER_URL "http://192.168.1.50:8000"

// Same value as APP_TOKEN in server/.env on that computer.
#define SERVER_TOKEN "change-me"
