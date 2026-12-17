#pragma once

// =============================================================================
// AI Greeter Robot — Robot Tiếp Thị / Lễ Tân Tự Động (SmartHomeSystem · ESP32)
// [ĐIỀN TẠI THỰC ĐỊA] Wi-Fi 2.4GHz, IP tĩnh Laptop i5 (Mosquitto :1883) & OTA
// =============================================================================

#define WIFI_SSID          "YOUR_WIFI_24GHZ_SSID"
#define WIFI_PASSWORD      "YOUR_WIFI_PASSWORD"

#define MQTT_HOST          "192.168.1.100"
#define MQTT_PORT          1883
#define MQTT_CLIENT_ID     "greeter-esp32-robot"

#define OTA_HOSTNAME       "greeter-robot-esp32"
#define OTA_PASSWORD       "greeter-ota-2026"

// Hợp đồng MQTT topics dùng chung với server-i5
#define TOPIC_ROBOT_CMD    "greeter/robot/cmd"
#define TOPIC_ROBOT_STATE  "greeter/robot/state"
