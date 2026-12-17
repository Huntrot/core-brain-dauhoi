#pragma once

// =============================================================================
// AI Greeter Robot — Robot Tiếp Thị / Lễ Tân Tự Động (SmartHomeSystem · ESP32)
// [ĐIỀN TẠI THỰC ĐỊA] Ánh xạ chân GPIO thực tế của thân robot lau nhà + ESP32
// =============================================================================

// --- Động cơ trái / phải (Cầu H TB6612FNG hoặc L298N) ---
#define PIN_MOTOR_L_PWM   25
#define PIN_MOTOR_L_IN1   26
#define PIN_MOTOR_L_IN2   27

#define PIN_MOTOR_R_PWM   14
#define PIN_MOTOR_R_IN1   12
#define PIN_MOTOR_R_IN2   13

// Chân STBY cho TB6612FNG (đặt -1 nếu dùng L298N)
#define PIN_MOTOR_STBY    33

// --- Cảm biến siêu âm HC-SR04 tránh vật cản phía trước ---
#define PIN_US_TRIG       5
#define PIN_US_ECHO       18

// --- Công tắc hành trình va chạm (Bumper - kéo nội trở INPUT_PULLUP, chạm = LOW) ---
#define PIN_BUMPER_LEFT   19
#define PIN_BUMPER_RIGHT  21

// --- Cảm biến dò line / Encoder (tùy chọn bổ sung tại thực địa) ---
#define PIN_LINE_LEFT     34
#define PIN_LINE_RIGHT    35

// --- Đèn LED trạng thái tích hợp trên mạch ESP32 ---
#define PIN_STATUS_LED    2
