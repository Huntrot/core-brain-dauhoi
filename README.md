# Đầu Hói Core (`core-brain-dauhoi`) — AI Home Brain · Module 1: AI Greeter Robot

Triển khai và kiểm thử toàn bộ phần mềm, AI và giả lập robot trên Laptop i7 trước khi đẩy lên GitHub và kéo về server Laptop i5.

---

## 1. Cấu Trúc Thư Mục

Backend `server-i5/` tổ chức theo **Modular Monolith**, khởi chạy qua `main.py`, không dùng `__init__.py`.

```text
01-remote-software/
├── README.md
├── server-i5/
│   ├── main.py                    # Entrypoint duy nhất (CLI + vòng đời module)
│   ├── config.yaml                # Cấu hình MQTT, Camera/ROI, Voice, Web
│   ├── .env.example               # Mẫu biến môi trường (PUBLIC_URL, PIN, RTSP, Cloudflare)
│   ├── requirement.txt            # Toàn bộ thư viện Python
│   ├── Update_Backend.bat         # Cập nhật 1-Click (pull -> pip -> pm2 -> /health/ready)
│   ├── Setup_Mosquitto.bat        # Tự cài Mosquitto Windows (winget) + chạy nền PM2 (port 1883)
│   ├── mosquitto/mosquitto.conf
│   ├── core/                      # Hạ tầng dùng chung (Core Brain)
│   │   ├── config.py              # Load & validate config.yaml + .env (hỗ trợ extra module config)
│   │   ├── logger.py              # Logging tập trung
│   │   ├── events.py              # BaseEvent + Schema JSON 4 MQTT topics
│   │   ├── mqtt_bus.py            # Paho-MQTT client dùng chung (auto-reconnect)
│   │   ├── registry.py            # Tự động phát hiện & nạp module mới trong modules/
│   │   └── module_base.py         # Interface BaseModule (start, stop, health)
│   ├── modules/                   # Mỗi chức năng là 1 module độc lập
│   │   ├── vision/                # YOLO + ROI 2 cửa + lọc báo giả
│   │   │   ├── service.py
│   │   │   ├── detector.py
│   │   │   └── calibrator.py
│   │   ├── orchestrator/          # State Machine + ưu tiên chủ nhà nói qua IMOU
│   │   │   ├── service.py
│   │   │   └── state_machine.py
│   │   ├── voice/                 # TTS (Google Dịch -> AI Voice Cloning) + ghi âm giọng mẫu + phát/ngắt loa
│   │   │   ├── service.py
│   │   │   ├── tts_engine.py
│   │   │   ├── voice_recorder.py
│   │   │   └── audio_player.py
│   │   ├── web/                   # FastAPI Dashboard + /health/ready
│   │   │   ├── service.py
│   │   │   ├── routes.py
│   │   │   └── templates/index.html
│   │   └── mock_robot/            # Giả lập ESP32 test End-to-End
│   │       └── service.py
│   └── data/
│       ├── audio_cache/
│       ├── captures/
│       ├── voice_samples/
│       └── logs/
├── web-dashboard/                 # Giao diện Admin Web + iPhone PWA (React + Vite theo Drone-FE)
│   ├── package.json
│   ├── src/
│   └── dist/                      # Bản build được FastAPI phục vụ trực tiếp tại /
├── firmware-esp32/                # Firmware PlatformIO (Non-blocking, Watchdog 3s, OTA)
│   ├── platformio.ini
│   └── src/
│       ├── pins.h
│       ├── secrets.h
│       ├── motor_control.h
│       ├── navigation.h
│       └── main.cpp
└── field-audit-kit/
    └── check_wifi_and_i5.ps1      # Đo ping Wi-Fi, CPU, RAM, Bluetooth trên Laptop i5
```

---

## 2. Cài Đặt & Vận Hành (`server-i5/`)

### Cài môi trường

```powershell
cd 01-remote-software/server-i5
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirement.txt
copy .env.example .env
.\Setup_Mosquitto.bat
```

### Chạy phát triển qua `main.py`

```powershell
python main.py                                         # Chạy full (ESP32 thật)
python main.py --mock-robot                            # Chạy full + giả lập ESP32
python main.py --modules orchestrator,voice,web        # Chạy chọn lọc module
python main.py --calibrate-roi                         # Vẽ vùng cửa ROI_MAIN / ROI_SIDE
```

### Chạy Production trên Laptop i5 (PM2 + Cloudflare Named Tunnel)

- **PM2 (chạy nền cả MQTT và Backend):**
  ```powershell
  .\Setup_Mosquitto.bat
  pm2 start "venv\Scripts\python.exe" --name "dauhoi-be" -- main.py
  pm2 save
  ```
- **Cloudflare Tunnel:** Trỏ domain của bạn về `http://127.0.0.1:8000` (MQTT `1883` và RTSP chạy nội bộ LAN).
  ```powershell
  .\cloudflared.exe tunnel run --token <CLOUDFLARE_TUNNEL_TOKEN>
  ```
- **Cập nhật nhanh:** Chạy [Update_Backend.bat](server-i5/Update_Backend.bat).
- **Khôi phục sau reboot:** Chạy `pm2 resurrect` và bật lại `cloudflared.exe`.

---

## 3. Hợp Đồng MQTT (Port `1883`)

| Topic | Hướng | Payload mẫu |
| :--- | :--- | :--- |
| `greeter/vision/event` | `vision` → `orchestrator` | `{"door": "main", "confidence": 0.87, "ts": 1733980000}` |
| `greeter/robot/cmd` | `orchestrator` → `ESP32` | `{"cmd": "GO_MAIN", "speed": 160}` |
| `greeter/robot/state` | `ESP32` → `orchestrator` | `{"state": "ARRIVED", "door": "main", "dist_cm": 85}` |
| `greeter/owner/control` | `web` → `orchestrator` | `{"owner_speaking": true}` |

---

## 4. Checklist (A1 → A8)

- [x] **A1.** MQTT Broker + `core/` + `main.py` (load `config.yaml` & `.env`, kết nối MQTT, quản lý module).
- [x] **A2.** `modules/vision/`: YOLO nhận diện người vào `ROI_MAIN`/`ROI_SIDE`, lọc báo giả, vẽ ROI bằng chuột.
- [x] **A3.** `modules/voice/`: TTS tiếng Việt (`gtts` Google Dịch ban đầu, sẵn sàng chuyển sang `edge_tts` / `cloned_voice`), ghi âm hồ sơ giọng mẫu (`voice_samples/`), phát câu tùy ý & ngắt tiếng tức thì khi `owner_speaking: true`.
- [x] **A4.** `modules/web/`: API + Dashboard (trạng thái, ảnh khuôn mặt khách Cửa chính/Cửa sau, Tiếp quản, Gọi về, E-STOP, ghi âm mẫu giọng, sửa lời chào, `/health/ready`).
- [x] **A5.** `modules/orchestrator/` + `modules/mock_robot/`: chạy thông suốt End-to-End qua `python main.py --mock-robot` (có hàng đợi `pending_door` cho 2 cửa).
- [x] **A6.** Hoàn thiện bộ khung `firmware-esp32/` (Non-blocking, Watchdog 3s, OTA, siêu âm/bumper).
- [x] **A7.** Hoàn thiện `field-audit-kit/check_wifi_and_i5.ps1`.
- [x] **A8.** Giao diện Admin Web + iPhone PWA (`web-dashboard/` theo đúng phong cách Admin của `Drone-FE.zip`, build sạch và phục vụ trực tiếp qua FastAPI).

---

## 5. Bàn Giao Sang Thực Địa (`02-onsite-hardware`)

1. Điền `PUBLIC_URL`, `WEB_ACCESS_PIN`, `CAMERA_RTSP_URL` vào `.env` và `config.yaml`.
2. Chạy `python main.py --calibrate-roi` trên khung hình camera thật.
3. Chuyển đầu ra âm thanh Laptop i5 sang Loa Bluetooth AI.
4. Điền Wi-Fi 2.4GHz + IP tĩnh i5 vào `firmware-esp32/src/secrets.h`, chân GPIO vào `pins.h` rồi nạp ESP32.

---

## 6. Mở Rộng Tính Năng Mới (Core Brain Plugin) & Ghi Chú Nâng Cấp Sau

### Thêm một tính năng mới vào Core Brain (chỉ 3 bước — không cần sửa `main.py` hay `core/`)
1. Tạo thư mục `server-i5/modules/<ten_tinh_nang>/service.py` chứa 1 lớp kế thừa `BaseModule` (có `start()`, `stop()`, `health()`).
2. Thêm `<ten_tinh_nang>` vào `modules.enabled` và (tùy chọn) thêm mục cấu hình riêng `<ten_tinh_nang>:` trong `config.yaml` (đọc qua `self.config.get_module_config("<ten_tinh_nang>")`).
3. Dùng tiền tố MQTT topic riêng (ví dụ `security/...`, `lighting/...`) trên cùng `self.mqtt_bus` để không trùng với `greeter/...`.

### Ghi chú nâng cấp sau (nhớ thực hiện khi scan)

- **Thay đổi giọng AI bằng giọng người chỉ định (AI Voice Cloning):**
  - Hiện tại giai đoạn đầu dùng giọng Google Dịch cơ bản (`voice.engine: "gtts"`).
  - Đã tạo sẵn chức năng ghi âm & quản lý hồ sơ giọng mẫu (`modules/voice/voice_recorder.py` → `data/voice_samples/`).
  - Về sau chỉ cần ghi âm **1 bản mẫu 30s–2 phút** của người chỉ định (qua Web/iPhone Voice Studio) và nối engine `cloned_voice` (ElevenLabs / F5-TTS / XTTS) để AI tự đọc **mọi câu thoại mở rộng không giới hạn** bằng đúng giọng người đó.
- **Bảo mật truy cập Web Dashboard & API (Tạm tắt ở bản thử nghiệm):**
  - Phiên bản thử nghiệm hiện tại **không áp dụng bất kỳ phương thức bảo mật/xác thực nào** (mở trực tiếp toàn bộ API & giao diện để dev/test nhanh).
  - Trước khi vận hành thật 24/7 qua Cloudflare Tunnel, cần nâng cấp bật lại bảo mật (`WEB_ACCESS_PIN` / JWT hoặc **Cloudflare Zero Trust Access OTP**) để bảo vệ các lệnh điều khiển robot (`E-STOP`, `Gọi về`, `Tiếp quản`, sửa lời chào, xem ảnh khuôn mặt khách).
