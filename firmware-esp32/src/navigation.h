#pragma once

#include <Arduino.h>
#include "pins.h"
#include "motor_control.h"

// Điều hướng robot: HC-SR04 + Bumper tránh vật cản + khung tuyến đường GO_MAIN / GO_SIDE / RETURN_HOME.

enum class NavTask : uint8_t {
    NONE = 0,
    GO_MAIN,
    GO_SIDE,
    RETURN_HOME
};

enum class NavEvent : uint8_t {
    NONE = 0,
    ARRIVED_MAIN,
    ARRIVED_SIDE,
    HOME_ARRIVED,
    OBSTACLE_DETECTED
};

namespace Navigation {

constexpr float OBSTACLE_STOP_CM = 25.0f;
// Thời gian chạy ước lượng ban đầu — sẽ tinh chỉnh bằng encoder / dò line tại thực địa (Nhánh 2)
constexpr uint32_t DEFAULT_TRAVEL_MS = 4000;

static NavTask activeTask = NavTask::NONE;
static uint32_t taskStartedAtMs = 0;
static int targetSpeed = 160;
static float lastDistanceCm = 999.0f;

inline void init() {
    pinMode(PIN_US_TRIG, OUTPUT);
    pinMode(PIN_US_ECHO, INPUT);
    pinMode(PIN_BUMPER_LEFT, INPUT_PULLUP);
    pinMode(PIN_BUMPER_RIGHT, INPUT_PULLUP);
    digitalWrite(PIN_US_TRIG, LOW);
}

inline float readUltrasonicOnceCm() {
    digitalWrite(PIN_US_TRIG, LOW);
    delayMicroseconds(2);
    digitalWrite(PIN_US_TRIG, HIGH);
    delayMicroseconds(10);
    digitalWrite(PIN_US_TRIG, LOW);

    // Timeout 15ms (~250cm) để không chặn vòng lặp lâu
    unsigned long duration = pulseIn(PIN_US_ECHO, HIGH, 15000UL);
    if (duration == 0) {
        return 250.0f;
    }
    return (duration * 0.0343f) / 2.0f;
}

inline float readUltrasonicCm() {
    // Lọc trung vị 3 mẫu chống nhiễu
    float a = readUltrasonicOnceCm();
    float b = readUltrasonicOnceCm();
    float c = readUltrasonicOnceCm();
    if (a > b) { float t = a; a = b; b = t; }
    if (b > c) { float t = b; b = c; c = t; }
    if (a > b) { float t = a; a = b; b = t; }
    lastDistanceCm = b;
    return lastDistanceCm;
}

inline bool isBumperTriggered() {
    return (digitalRead(PIN_BUMPER_LEFT) == LOW) || (digitalRead(PIN_BUMPER_RIGHT) == LOW);
}

inline void startTask(NavTask task, int speed) {
    activeTask = task;
    targetSpeed = constrain(speed, 60, 255);
    taskStartedAtMs = millis();

    if (task == NavTask::GO_MAIN || task == NavTask::GO_SIDE) {
        MotorControl::drive(targetSpeed, targetSpeed);
    } else if (task == NavTask::RETURN_HOME) {
        MotorControl::drive(-targetSpeed, -targetSpeed);
    } else {
        MotorControl::brake();
    }
}

inline void stopAll() {
    activeTask = NavTask::NONE;
    MotorControl::brake();
}

inline NavEvent update() {
    if (activeTask == NavTask::NONE) {
        return NavEvent::NONE;
    }

    // 1. An toàn vật cản ưu tiên cao nhất
    if (isBumperTriggered() || readUltrasonicCm() < OBSTACLE_STOP_CM) {
        stopAll();
        return NavEvent::OBSTACLE_DETECTED;
    }

    // 2. Kiểm tra hoàn thành tuyến (khung thời gian — thay bằng dò line / encoder ở Nhánh 2)
    if (millis() - taskStartedAtMs >= DEFAULT_TRAVEL_MS) {
        NavTask finished = activeTask;
        stopAll();
        if (finished == NavTask::GO_MAIN) return NavEvent::ARRIVED_MAIN;
        if (finished == NavTask::GO_SIDE) return NavEvent::ARRIVED_SIDE;
        if (finished == NavTask::RETURN_HOME) return NavEvent::HOME_ARRIVED;
    }

    return NavEvent::NONE;
}

inline float getLastDistanceCm() {
    return lastDistanceCm;
}

}  // namespace Navigation
