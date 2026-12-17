#pragma once

#include <Arduino.h>
#include "pins.h"

// Điều khiển 2 bánh độc lập bằng PWM (ESP32 LEDC), hỗ trợ giảm tốc mềm và phanh tức thì.

namespace MotorControl {

constexpr uint8_t PWM_CH_LEFT  = 0;
constexpr uint8_t PWM_CH_RIGHT = 1;
constexpr uint32_t PWM_FREQ_HZ = 20000;
constexpr uint8_t PWM_RES_BITS = 8;

static int currentLeftSpeed  = 0;
static int currentRightSpeed = 0;

inline void init() {
    pinMode(PIN_MOTOR_L_IN1, OUTPUT);
    pinMode(PIN_MOTOR_L_IN2, OUTPUT);
    pinMode(PIN_MOTOR_R_IN1, OUTPUT);
    pinMode(PIN_MOTOR_R_IN2, OUTPUT);

    if (PIN_MOTOR_STBY >= 0) {
        pinMode(PIN_MOTOR_STBY, OUTPUT);
        digitalWrite(PIN_MOTOR_STBY, HIGH);
    }

    ledcSetup(PWM_CH_LEFT, PWM_FREQ_HZ, PWM_RES_BITS);
    ledcAttachPin(PIN_MOTOR_L_PWM, PWM_CH_LEFT);
    ledcSetup(PWM_CH_RIGHT, PWM_FREQ_HZ, PWM_RES_BITS);
    ledcAttachPin(PIN_MOTOR_R_PWM, PWM_CH_RIGHT);

    currentLeftSpeed = 0;
    currentRightSpeed = 0;
}

inline void applyWheel(uint8_t ch, int in1, int in2, int speed) {
    int clamped = constrain(speed, -255, 255);
    if (clamped > 0) {
        digitalWrite(in1, HIGH);
        digitalWrite(in2, LOW);
        ledcWrite(ch, clamped);
    } else if (clamped < 0) {
        digitalWrite(in1, LOW);
        digitalWrite(in2, HIGH);
        ledcWrite(ch, -clamped);
    } else {
        digitalWrite(in1, LOW);
        digitalWrite(in2, LOW);
        ledcWrite(ch, 0);
    }
}

inline void drive(int leftSpeed, int rightSpeed) {
    currentLeftSpeed  = constrain(leftSpeed, -255, 255);
    currentRightSpeed = constrain(rightSpeed, -255, 255);
    applyWheel(PWM_CH_LEFT, PIN_MOTOR_L_IN1, PIN_MOTOR_L_IN2, currentLeftSpeed);
    applyWheel(PWM_CH_RIGHT, PIN_MOTOR_R_IN1, PIN_MOTOR_R_IN2, currentRightSpeed);
}

inline void brake() {
    // Phanh chủ động (short-brake) dừng ngay lập tức
    digitalWrite(PIN_MOTOR_L_IN1, HIGH);
    digitalWrite(PIN_MOTOR_L_IN2, HIGH);
    digitalWrite(PIN_MOTOR_R_IN1, HIGH);
    digitalWrite(PIN_MOTOR_R_IN2, HIGH);
    ledcWrite(PWM_CH_LEFT, 0);
    ledcWrite(PWM_CH_RIGHT, 0);
    currentLeftSpeed = 0;
    currentRightSpeed = 0;
}

inline bool isMoving() {
    return currentLeftSpeed != 0 || currentRightSpeed != 0;
}

}  // namespace MotorControl
