"""Cong cu test ket noi & hien thi truc tiep Camera RTSP (SmartHomeSystem).

Ho tro chuyen nhanh kenh 1..8 tren dau ghi 192.168.1.199 de tim dung mat camera
quay Cua chinh / Cua phu, hoac truyen truc tiep link RTSP bat ky (--url).

Cach chay tren Laptop i5 (dung san venv cua server-i5):
  ..\\server-i5\\venv\\Scripts\\python.exe test_camera_live.py
  ..\\server-i5\\venv\\Scripts\\python.exe test_camera_live.py --channel 2
  ..\\server-i5\\venv\\Scripts\\python.exe test_camera_live.py --probe-all
  ..\\server-i5\\venv\\Scripts\\python.exe test_camera_live.py --url "rtsp://admin:L2749835@192.168.0.100:554/cam/realmonitor?channel=1&subtype=1"

Phim tat tren cua so hien thi:
  - Phim 1..8 : Doi kenh (channel 1 -> 8) tren dau ghi
  - Phim m    : Doi luong phu (subtype=1, nhe cho AI) <-> luong chinh (subtype=0, HD)
  - Phim s    : Chup luu anh tinh (.jpg) vao thu muc snapshots/
  - Phim q/ESC: Thoat
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# Ep RTSP chay qua TCP de hinh anh muot, khong bi nhoe/vo hinh tren dau ghi Dahua/IMOU
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

import cv2

DEFAULT_HOST = "192.168.1.199"
DEFAULT_PORT = 554
DEFAULT_USER = "admin"
DEFAULT_PASS = "admin%40123"


def build_dvr_url(host: str, port: int, user: str, password: str, channel: int, subtype: int) -> str:
    return f"rtsp://{user}:{password}@{host}:{port}/cam/realmonitor?channel={channel}&subtype={subtype}"


def open_rtsp(url: str) -> cv2.VideoCapture:
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def probe_channels(host: str, port: int, user: str, password: str, max_ch: int, subtype: int, save_dir: Path) -> int:
    print(f"=== DANG QUET KENH 1..{max_ch} TREN DAU GHI {host}:{port} (subtype={subtype}) ===")
    save_dir.mkdir(parents=True, exist_ok=True)
    ok_channels: list[int] = []

    for ch in range(1, max_ch + 1):
        url = build_dvr_url(host, port, user, password, ch, subtype)
        cap = open_rtsp(url)
        frame = None
        if cap.isOpened():
            for _ in range(10):
                ret, img = cap.read()
                if ret and img is not None:
                    frame = img
                    break
        cap.release()

        if frame is not None:
            h, w = frame.shape[:2]
            out_path = save_dir / f"probe_ch{ch}_sub{subtype}.jpg"
            cv2.imwrite(str(out_path), frame)
            ok_channels.append(ch)
            print(f"  [OK  ] Channel {ch}: {w}x{h} -> da luu anh mau: {out_path.name}")
            print(f"         RTSP: {url}")
        else:
            print(f"  [FAIL] Channel {ch}: khong co tin hieu")

    print("=================================================================")
    print(f"TONG KET: Phat hien {len(ok_channels)}/{max_ch} kenh hoat dong: {ok_channels}")
    print(f"Anh mau da luu tai: {save_dir}")
    return 0 if ok_channels else 1


def run_viewer(
    custom_url: str | None,
    host: str,
    port: int,
    user: str,
    password: str,
    channel: int,
    subtype: int,
    save_dir: Path,
) -> int:
    current_ch = channel
    current_sub = subtype

    def current_url() -> str:
        if custom_url:
            return custom_url
        return build_dvr_url(host, port, user, password, current_ch, current_sub)

    url = current_url()
    print(f"[INFO] Dang ket noi: {url}")
    cap = open_rtsp(url)
    if not cap.isOpened():
        print(f"[LOI] Khong mo duoc luong RTSP: {url}")
        print("      Goi y: Thu doi kenh (--channel 2 hoac 4) hoac chay --probe-all de quet kenh.")
        return 1

    window_name = "AI Greeter Robot - Test Camera Live (1-8:Kenh | M:Sub/Main | S:Chup | Q:Thoat)"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_name, 960, 540)

    fps = 0.0
    frame_count = 0
    fps_timer = time.monotonic()
    status_text = ""
    status_until = 0.0
    fail_streak = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret or frame is None:
                fail_streak += 1
                if fail_streak >= 15:
                    print("[CANH BAO] Mat khung hinh, dang ket noi lai...")
                    cap.release()
                    time.sleep(0.5)
                    cap = open_rtsp(url)
                    fail_streak = 0
                key = cv2.waitKey(30) & 0xFF
                if key in (ord("q"), ord("Q"), 27):
                    break
                continue

            fail_streak = 0
            frame_count += 1
            now = time.monotonic()
            if now - fps_timer >= 1.0:
                fps = frame_count / (now - fps_timer)
                frame_count = 0
                fps_timer = now

            h, w = frame.shape[:2]
            display = frame.copy()

            # Thanh thong tin HUD tren cung
            cv2.rectangle(display, (0, 0), (w, 38), (20, 20, 20), -1)
            if custom_url:
                info = f"CUSTOM RTSP | {w}x{h} | {fps:.1f} FPS | S:Chup  Q:Thoat"
            else:
                stream_label = "SUB(AI)" if current_sub == 1 else "MAIN(HD)"
                info = f"{host} CH{current_ch} [{stream_label}] | {w}x{h} | {fps:.1f} FPS | 1-8:Kenh  M:Luong  S:Chup  Q:Thoat"

            cv2.putText(
                display,
                info,
                (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55 if w >= 800 else 0.42,
                (0, 255, 140),
                1,
                cv2.LINE_AA,
            )

            if status_text and now < status_until:
                cv2.rectangle(display, (0, h - 34), (w, h), (20, 20, 20), -1)
                cv2.putText(
                    display,
                    status_text,
                    (10, h - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55 if w >= 800 else 0.42,
                    (0, 220, 255),
                    1,
                    cv2.LINE_AA,
                )

            cv2.imshow(window_name, display)
            key = cv2.waitKey(1) & 0xFF

            if key in (ord("q"), ord("Q"), 27):
                break
            elif key in (ord("s"), ord("S")):
                save_dir.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                name = f"snap_custom_{stamp}.jpg" if custom_url else f"snap_ch{current_ch}_sub{current_sub}_{stamp}.jpg"
                out_file = save_dir / name
                cv2.imwrite(str(out_file), frame)
                print(f"[CHUP ANH] Da luu: {out_file}")
                status_text = f"Da luu anh: {out_file.name}"
                status_until = time.monotonic() + 3.0
            elif not custom_url and ord("1") <= key <= ord("8"):
                new_ch = key - ord("0")
                if new_ch != current_ch:
                    current_ch = new_ch
                    url = current_url()
                    print(f"[INFO] Chuyen sang Kenh {current_ch}: {url}")
                    cap.release()
                    cap = open_rtsp(url)
                    status_text = f"Dang mo Kenh {current_ch}..."
                    status_until = time.monotonic() + 2.0
            elif not custom_url and key in (ord("m"), ord("M")):
                current_sub = 0 if current_sub == 1 else 1
                url = current_url()
                print(f"[INFO] Doi luong subtype={current_sub}: {url}")
                cap.release()
                cap = open_rtsp(url)
                status_text = f"Da chuyen sang {'MAIN (HD)' if current_sub == 0 else 'SUB (AI muot)'}"
                status_until = time.monotonic() + 2.0
    finally:
        cap.release()
        cv2.destroyAllWindows()

    print("[INFO] Da dong cua so test camera.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Test ket noi & xem truc tiep Camera RTSP (SmartHomeSystem)")
    parser.add_argument("--url", type=str, default=None, help="Link RTSP tuy chinh (bo qua host/channel)")
    parser.add_argument("--host", type=str, default=DEFAULT_HOST, help=f"IP dau ghi/camera (mac dinh: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Cong RTSP (mac dinh: {DEFAULT_PORT})")
    parser.add_argument("--user", type=str, default=DEFAULT_USER, help=f"Tai khoan RTSP (mac dinh: {DEFAULT_USER})")
    parser.add_argument("--password", type=str, default=DEFAULT_PASS, help="Mat khau RTSP (da URL-encode)")
    parser.add_argument("--channel", type=int, default=2, help="Kenh bat dau (mac dinh: 2)")
    parser.add_argument("--subtype", type=int, choices=[0, 1], default=1, help="1=Luong phu nhe AI, 0=Luong chinh HD")
    parser.add_argument("--probe-all", action="store_true", help="Quet nhanh kenh 1..8, luu anh mau tung kenh roi thoat")
    parser.add_argument("--max-channels", type=int, default=8, help="So kenh toi da khi quet --probe-all (mac dinh: 8)")
    args = parser.parse_args()

    save_dir = Path(__file__).resolve().parent / "snapshots"

    if args.probe_all:
        return probe_channels(args.host, args.port, args.user, args.password, args.max_channels, args.subtype, save_dir)

    return run_viewer(args.url, args.host, args.port, args.user, args.password, args.channel, args.subtype, save_dir)


if __name__ == "__main__":
    raise SystemExit(main())
