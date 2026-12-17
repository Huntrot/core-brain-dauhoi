// AI Greeter Robot — Robot Tiếp Thị / Lễ Tân Tự Động (SmartHomeSystem · Firmware ESP32)
#include <Arduino.h>
#include <WiFi.h>
#include <ArduinoOTA.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

#include "pins.h"
#include "secrets.h"
#include "motor_control.h"
#include "navigation.h"

namespace {

WiFiClient wifiClient;
PubSubClient mqttClient(wifiClient);

constexpr uint32_t WATCHDOG_TIMEOUT_MS = 3000;
constexpr uint32_t RECONNECT_INTERVAL_MS = 2000;

uint32_t lastLinkOkMs = 0;
uint32_t lastReconnectAttemptMs = 0;

void publishRobotState(const char* state, const char* door = nullptr) {
    if (!mqttClient.connected()) {
        return;
    }
    JsonDocument doc;
    doc["state"] = state;
    if (door != nullptr) {
        doc["door"] = door;
    }
    doc["dist_cm"] = roundf(Navigation::getLastDistanceCm() * 10.0f) / 10.0f;

    char buffer[160];
    size_t len = serializeJson(doc, buffer, sizeof(buffer));
    mqttClient.publish(TOPIC_ROBOT_STATE, reinterpret_cast<const uint8_t*>(buffer), len, false);
}

void onMqttMessage(char* topic, byte* payload, unsigned int length) {
    if (strcmp(topic, TOPIC_ROBOT_CMD) != 0) {
        return;
    }

    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, payload, length);
    if (err) {
        Serial.printf("[MQTT] JSON lỗi: %s\n", err.c_str());
        return;
    }

    const char* cmd = doc["cmd"] | "";
    int speed = doc["speed"] | 160;
    Serial.printf("[MQTT] Nhận lệnh: %s (speed=%d)\n", cmd, speed);

    if (strcmp(cmd, "GO_MAIN") == 0) {
        Navigation::startTask(NavTask::GO_MAIN, speed);
        publishRobotState("MOVING", "main");
    } else if (strcmp(cmd, "GO_SIDE") == 0) {
        Navigation::startTask(NavTask::GO_SIDE, speed);
        publishRobotState("MOVING", "side");
    } else if (strcmp(cmd, "RETURN_HOME") == 0) {
        Navigation::startTask(NavTask::RETURN_HOME, speed);
        publishRobotState("MOVING");
    } else if (strcmp(cmd, "STOP") == 0) {
        Navigation::stopAll();
        publishRobotState("IDLE");
    }
}

void ensureConnections() {
    uint32_t now = millis();

    if (WiFi.status() == WL_CONNECTED && mqttClient.connected()) {
        lastLinkOkMs = now;
        digitalWrite(PIN_STATUS_LED, HIGH);
        return;
    }

    digitalWrite(PIN_STATUS_LED, LOW);

    // Safety Watchdog: mất kết nối Wi-Fi/MQTT quá 3 giây khi đang di chuyển -> tự phanh ngay
    if (MotorControl::isMoving() && (now - lastLinkOkMs >= WATCHDOG_TIMEOUT_MS)) {
        Serial.println("[WATCHDOG] Mất kết nối quá 3s -> PHANH KHẨN CẤP!");
        Navigation::stopAll();
    }

    if (now - lastReconnectAttemptMs < RECONNECT_INTERVAL_MS) {
        return;
    }
    lastReconnectAttemptMs = now;

    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("[WiFi] Đang kết nối lại Wi-Fi 2.4GHz...");
        WiFi.reconnect();
        return;
    }

    Serial.printf("[MQTT] Đang kết nối %s:%d ...\n", MQTT_HOST, MQTT_PORT);
    if (mqttClient.connect(MQTT_CLIENT_ID)) {
        Serial.println("[MQTT] Đã kết nối Broker!");
        mqttClient.subscribe(TOPIC_ROBOT_CMD);
        lastLinkOkMs = now;
        publishRobotState("IDLE");
    }
}

void setupOta() {
    ArduinoOTA.setHostname(OTA_HOSTNAME);
    ArduinoOTA.setPassword(OTA_PASSWORD);
    ArduinoOTA.onStart([]() {
        Navigation::stopAll();
        Serial.println("[OTA] Bắt đầu nạp firmware qua Wi-Fi...");
    });
    ArduinoOTA.onEnd([]() {
        Serial.println("[OTA] Nạp firmware thành công!");
    });
    ArduinoOTA.begin();
}

}  // namespace

void setup() {
    Serial.begin(115200);
    pinMode(PIN_STATUS_LED, OUTPUT);
    digitalWrite(PIN_STATUS_LED, LOW);

    MotorControl::init();
    Navigation::init();

    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    mqttClient.setServer(MQTT_HOST, MQTT_PORT);
    mqttClient.setCallback(onMqttMessage);

    setupOta();
    lastLinkOkMs = millis();
    Serial.println("[ESP32] AI Greeter Robot firmware đã khởi động.");
}

void loop() {
    ensureConnections();

    if (WiFi.status() == WL_CONNECTED) {
        ArduinoOTA.handle();
    }

    if (mqttClient.connected()) {
        mqttClient.loop();
    }

    NavEvent ev = Navigation::update();
    switch (ev) {
        case NavEvent::ARRIVED_MAIN:
            publishRobotState("ARRIVED", "main");
            break;
        case NavEvent::ARRIVED_SIDE:
            publishRobotState("ARRIVED", "side");
            break;
        case NavEvent::HOME_ARRIVED:
            publishRobotState("HOME_ARRIVED");
            break;
        case NavEvent::OBSTACLE_DETECTED:
            publishRobotState("OBSTACLE");
            break;
        case NavEvent::NONE:
            break;
    }
}
