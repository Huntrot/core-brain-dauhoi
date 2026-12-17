import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  Bot,
  Camera,
  Home,
  LayoutDashboard,
  Mic,
  MicOff,
  Moon,
  OctagonAlert,
  PanelLeftClose,
  PanelLeftOpen,
  Play,
  Radio,
  RefreshCw,
  Save,
  Settings,
  ShieldAlert,
  Square,
  Sun,
  Trash2,
  Users,
  Volume2,
  X,
} from "lucide-react";
import {
  api,
  DoorName,
  getApiBaseUrl,
  GreetingsPayload,
  resolveAssetUrl,
  setApiBaseUrl,
  SystemStatus,
  TimePeriod,
  VisitorRecord,
  VoiceEngine,
  VoiceProfilesPayload,
} from "./api";

type TabId = "dashboard" | "visitors" | "voice" | "settings";

function doorLabel(door: DoorName | null | undefined): string {
  if (door === "main") return "Cửa chính";
  if (door === "side") return "Cửa sau";
  return "--";
}

export default function App() {
  const [tab, setTab] = useState<TabId>("dashboard");
  const [theme, setTheme] = useState<"dark" | "light">(
    () => (localStorage.getItem("smarthome_theme") as "dark" | "light") || "dark"
  );
  const [collapsed, setCollapsed] = useState(false);
  const [toastMsg, setToastMsg] = useState<string>("");

  // Dữ liệu live
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [visitors, setVisitors] = useState<VisitorRecord[]>([]);
  const [doorFilter, setDoorFilter] = useState<DoorName | "">("");
  const [previewVisitor, setPreviewVisitor] = useState<VisitorRecord | null>(null);

  // Voice Studio
  const [greetingsData, setGreetingsData] = useState<GreetingsPayload | null>(null);
  const [editPeriod, setEditPeriod] = useState<TimePeriod>("morning");
  const [editDoor, setEditDoor] = useState<DoorName>("main");
  const [editText, setEditText] = useState("");
  const [customSpeakText, setCustomSpeakText] = useState("");
  const [profilesData, setProfilesData] = useState<VoiceProfilesPayload | null>(null);
  const [profileName, setProfileName] = useState("");
  const [recording, setRecording] = useState(false);
  const [recSeconds, setRecSeconds] = useState(0);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  // Settings
  const [serverUrlInput, setServerUrlInput] = useState(getApiBaseUrl());
  const [healthResult, setHealthResult] = useState<string>("");

  const notify = useCallback((msg: string) => {
    setToastMsg(msg);
    window.setTimeout(() => setToastMsg((prev) => (prev === msg ? "" : prev)), 2800);
  }, []);

  const toggleTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    localStorage.setItem("smarthome_theme", next);
  };

  const refreshStatus = useCallback(async () => {
    try {
      const data = await api.getStatus();
      setStatus(data);
    } catch {
      // Bỏ qua khi đang mất mạng tạm thời
    }
  }, []);

  const refreshVisitors = useCallback(async () => {
    try {
      const data = await api.getVisitors(doorFilter);
      setVisitors(data.items);
    } catch {
      // ignore
    }
  }, [doorFilter]);

  const refreshVoice = useCallback(async () => {
    try {
      const [g, p] = await Promise.all([api.getGreetings(), api.getVoiceProfiles()]);
      setGreetingsData(g);
      setProfilesData(p);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    refreshStatus();
    refreshVisitors();
    refreshVoice();
    const id = window.setInterval(() => {
      refreshStatus();
      if (tab === "visitors" || tab === "dashboard") refreshVisitors();
    }, 2500);
    return () => window.clearInterval(id);
  }, [refreshStatus, refreshVisitors, refreshVoice, tab]);

  useEffect(() => {
    if (greetingsData) {
      setEditText(greetingsData.greetings[editPeriod]?.[editDoor] || "");
    }
  }, [greetingsData, editPeriod, editDoor]);

  useEffect(() => {
    if (!recording) {
      setRecSeconds(0);
      return;
    }
    const id = window.setInterval(() => setRecSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [recording]);

  // Actions
  const handleToggleTakeover = async () => {
    const next = !(status?.owner_speaking ?? false);
    try {
      await api.setTakeover(next);
      notify(next ? "Đã tắt tiếng AI — Chủ nhà tiếp quản IMOU" : "Đã bật lại chế độ AI tự động");
      refreshStatus();
    } catch (err) {
      notify(`Lỗi: ${(err as Error).message}`);
    }
  };

  const handleReturnHome = async () => {
    try {
      await api.returnHome();
      notify("Đã gửi lệnh gọi robot về vị trí chờ");
      refreshStatus();
    } catch (err) {
      notify(`Lỗi: ${(err as Error).message}`);
    }
  };

  const handleEstop = async () => {
    try {
      await api.estop();
      notify("ĐÃ KÍCH HOẠT DỪNG KHẨN CẤP (E-STOP)!");
      refreshStatus();
    } catch (err) {
      notify(`Lỗi: ${(err as Error).message}`);
    }
  };

  const handleSaveGreeting = async () => {
    if (!editText.trim()) return;
    try {
      await api.updateGreeting(editPeriod, editDoor, editText.trim());
      notify("Đã lưu lời chào và cập nhật cache âm thanh");
      refreshVoice();
    } catch (err) {
      notify(`Lỗi lưu lời chào: ${(err as Error).message}`);
    }
  };

  const handleSpeakNow = async (text: string) => {
    if (!text.trim()) return;
    try {
      await api.speakText(text.trim());
      notify("Đang phát âm thanh trên loa...");
    } catch (err) {
      notify(`Không phát được: ${(err as Error).message}`);
    }
  };

  const handleChangeEngine = async (engine: VoiceEngine, activeProfile?: string) => {
    try {
      await api.updateVoiceEngine(engine, activeProfile);
      notify(`Đã chuyển bộ máy giọng sang: ${engine}`);
      refreshVoice();
      refreshStatus();
    } catch (err) {
      notify(`Lỗi đổi bộ máy giọng: ${(err as Error).message}`);
    }
  };

  const handleToggleRecord = async () => {
    if (recording && recorderRef.current) {
      recorderRef.current.stop();
      setRecording(false);
      return;
    }
    const name = profileName.trim() || "Giong Chu Nha";
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      chunksRef.current = [];
      const mr = new MediaRecorder(stream);
      mr.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: "audio/webm" });
        try {
          await api.uploadVoiceProfile(name, blob, "sample.webm");
          notify(`Đã lưu hồ sơ giọng mẫu "${name}"`);
          setProfileName("");
          refreshVoice();
        } catch (err) {
          notify(`Lỗi lưu giọng mẫu: ${(err as Error).message}`);
        }
      };
      recorderRef.current = mr;
      mr.start();
      setRecording(true);
    } catch {
      notify("Không mở được micro (cần truy cập qua HTTPS Cloudflare hoặc localhost).");
    }
  };

  const handleDeleteProfile = async (id: string) => {
    try {
      await api.deleteVoiceProfile(id);
      notify(`Đã xóa hồ sơ "${id}"`);
      refreshVoice();
    } catch (err) {
      notify(`Lỗi xóa hồ sơ: ${(err as Error).message}`);
    }
  };

  const handleSaveServerUrl = async () => {
    setApiBaseUrl(serverUrlInput);
    try {
      const res = await api.healthReady();
      setHealthResult(`Kết nối OK — ${res.project} (MQTT: ${res.mqtt_connected ? "OK" : "OFF"})`);
      notify("Đã lưu địa chỉ server & kiểm tra thành công");
      refreshStatus();
      refreshVisitors();
      refreshVoice();
    } catch (err) {
      setHealthResult(`Không kết nối được: ${(err as Error).message}`);
    }
  };

  const navItems: { id: TabId; label: string; shortLabel: string; icon: typeof LayoutDashboard }[] = [
    { id: "dashboard", label: "Tổng quan & Điều khiển", shortLabel: "Điều khiển", icon: LayoutDashboard },
    { id: "visitors", label: "Nhật ký & Khuôn mặt", shortLabel: "Khách vào", icon: Users },
    { id: "voice", label: "Phòng thu Giọng nói", shortLabel: "Giọng nói", icon: Volume2 },
    { id: "settings", label: "Cài đặt & Kết nối", shortLabel: "Cài đặt", icon: Settings },
  ];

  return (
    <div className="admin-app" data-admin-theme={theme}>
      <div className={`admin-workspace ${collapsed ? "sidebar-collapsed" : ""}`}>
        {/* Sidebar (Desktop) */}
        <aside className="admin-sidebar">
          <div className="brand-row">
            <div className="brand-title">
              <div className="brand-badge">
                <Bot size={18} />
              </div>
              {!collapsed && (
                <span>
                  Đầu Hói <span className="brand-accent">AI</span>
                </span>
              )}
            </div>
            <button
              className="icon-btn"
              onClick={() => setCollapsed((c) => !c)}
              title="Thu gọn / Mở rộng menu"
            >
              {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
            </button>
          </div>

          {!collapsed && <div className="nav-caption">Quản trị hệ thống</div>}
          <nav className="side-nav">
            {navItems.map((item) => {
              const IconComp = item.icon;
              return (
                <button
                  key={item.id}
                  className={`nav-item ${tab === item.id ? "active" : ""}`}
                  onClick={() => setTab(item.id)}
                  title={item.label}
                >
                  <IconComp size={18} strokeWidth={1.7} />
                  {!collapsed && <span>{item.label}</span>}
                </button>
              );
            })}
          </nav>
        </aside>

        {/* Main Column */}
        <div className="admin-main-col">
          <header className="admin-header">
            <div className="header-left">
              <strong style={{ fontSize: 15 }}>Đầu Hói Core</strong>
              <span className={`badge ${status?.mqtt_connected ? "badge-green" : "badge-red"}`}>
                <Radio size={12} />
                {status?.mqtt_connected ? "MQTT Online" : "MQTT Offline"}
              </span>
            </div>
            <div className="header-right">
              <button className="icon-btn" onClick={() => { refreshStatus(); refreshVisitors(); }} title="Làm mới">
                <RefreshCw size={16} />
              </button>
              <button className="icon-btn" onClick={toggleTheme} title="Đổi giao diện Sáng / Tối">
                {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
              </button>
            </div>
          </header>

          <main className="admin-content">
            {/* TAB 1: DASHBOARD */}
            {tab === "dashboard" && (
              <>
                <h1 className="page-title">Tổng quan &amp; Điều khiển Robot</h1>
                <p className="page-subtitle">
                  Đầu Hói Core (core-brain-dauhoi) · Module 1: AI Greeter Robot (Cửa chính &amp; Cửa sau)
                </p>

                <div className="metrics-grid">
                  <div className="admin-metric-card is-accent">
                    <div className="admin-metric-top">
                      <span>Trạng thái điều phối</span>
                      <Bot size={16} />
                    </div>
                    <strong>{status?.workflow_state || "IDLE"}</strong>
                    <div className="admin-metric-helper">Phần cứng: {status?.robot_state || "--"}</div>
                  </div>

                  <div className="admin-metric-card">
                    <div className="admin-metric-top">
                      <span>Cửa phục vụ / Đang chờ</span>
                      <Camera size={16} />
                    </div>
                    <strong>
                      {doorLabel(status?.current_door)} / {doorLabel(status?.pending_door)}
                    </strong>
                    <div className="admin-metric-helper">
                      Khoảng cách cản: {status?.dist_cm != null ? `${status.dist_cm} cm` : "--"}
                    </div>
                  </div>

                  <div className="admin-metric-card">
                    <div className="admin-metric-top">
                      <span>Đàm thoại IMOU</span>
                      {status?.owner_speaking ? <Mic size={16} /> : <MicOff size={16} />}
                    </div>
                    <strong>{status?.owner_speaking ? "Chủ nhà đang nói" : "AI tự động"}</strong>
                    <div className="admin-metric-helper">
                      Bộ máy giọng: {status?.voice_engine || "gtts"}
                    </div>
                  </div>

                  <div className="admin-metric-card">
                    <div className="admin-metric-top">
                      <span>Khách đã ghi nhận</span>
                      <Users size={16} />
                    </div>
                    <strong>{visitors.length}</strong>
                    <div className="admin-metric-helper">Lưu ảnh tức thì cả 2 cửa</div>
                  </div>
                </div>

                <div className="panel">
                  <div className="panel-header">
                    <h2 className="panel-title">
                      <Activity size={17} /> Thao tác điều khiển nhanh
                    </h2>
                  </div>
                  <div className="btn-grid">
                    <button className="btn btn-orange" onClick={handleToggleTakeover}>
                      {status?.owner_speaking ? <MicOff size={17} /> : <Mic size={17} />}
                      {status?.owner_speaking
                        ? "Kết thúc IMOU (Bật lại AI)"
                        : "Chủ nhà nói qua IMOU (Tắt AI)"}
                    </button>
                    <button className="btn btn-blue" onClick={handleReturnHome}>
                      <Home size={17} /> Gọi robot về chỗ
                    </button>
                    <button className="btn btn-red" onClick={handleEstop}>
                      <OctagonAlert size={17} /> DỪNG KHẨN CẤP (E-STOP)
                    </button>
                  </div>
                </div>

                <div className="panel">
                  <div className="panel-header">
                    <h2 className="panel-title">Trạng thái các Module hệ thống</h2>
                  </div>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    {status?.modules && Object.keys(status.modules).length > 0 ? (
                      Object.entries(status.modules).map(([name, info]) => (
                        <span
                          key={name}
                          className={`badge ${info.running ? "badge-green" : "badge-red"}`}
                        >
                          {name}: {info.running ? "RUNNING" : "STOPPED"}
                        </span>
                      ))
                    ) : (
                      <span className="page-subtitle" style={{ margin: 0 }}>
                        Chưa nhận được thông tin module từ backend.
                      </span>
                    )}
                  </div>
                </div>
              </>
            )}

            {/* TAB 2: VISITORS GALLERY */}
            {tab === "visitors" && (
              <>
                <h1 className="page-title">Nhật ký &amp; Khuôn mặt khách</h1>
                <p className="page-subtitle">
                  Tự động chụp tức thì cả Cửa chính &amp; Cửa sau (kể cả khi robot đang bận)
                </p>

                <div className="panel">
                  <div className="panel-header">
                    <h2 className="panel-title">Lọc theo cửa ({visitors.length} lượt)</h2>
                    <div style={{ display: "flex", gap: 8 }}>
                      {(["", "main", "side"] as const).map((f) => (
                        <button
                          key={f || "all"}
                          className={`btn ${doorFilter === f ? "btn-orange" : ""}`}
                          style={{ padding: "6px 12px", fontSize: 13 }}
                          onClick={() => setDoorFilter(f)}
                        >
                          {f === "" ? "Tất cả" : doorLabel(f)}
                        </button>
                      ))}
                    </div>
                  </div>

                  {visitors.length === 0 ? (
                    <p className="page-subtitle" style={{ margin: 0 }}>
                      Chưa có khách nào được ghi nhận.
                    </p>
                  ) : (
                    <div className="visitors-grid">
                      {visitors.map((v, idx) => (
                        <div
                          key={`${v.ts}-${idx}`}
                          className="visitor-card"
                          onClick={() => setPreviewVisitor(v)}
                        >
                          {v.crop_url ? (
                            <img
                              className="visitor-thumb"
                              src={resolveAssetUrl(v.crop_url)}
                              alt={`Khách ${doorLabel(v.door)}`}
                            />
                          ) : (
                            <div className="visitor-thumb" />
                          )}
                          <div className="visitor-meta">
                            <div
                              style={{
                                display: "flex",
                                justifyContent: "space-between",
                                alignItems: "center",
                                marginBottom: 4,
                              }}
                            >
                              <span
                                className={`badge ${
                                  v.door === "main" ? "badge-orange" : "badge-blue"
                                }`}
                              >
                                {doorLabel(v.door)}
                              </span>
                              <span style={{ color: "var(--admin-muted)", fontSize: 12 }}>
                                {Math.round(v.confidence * 100)}%
                              </span>
                            </div>
                            <div style={{ color: "var(--admin-muted)", fontSize: 12 }}>
                              {v.iso_time}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}

            {/* TAB 3: VOICE STUDIO */}
            {tab === "voice" && (
              <>
                <h1 className="page-title">Phòng thu Giọng nói &amp; Kịch bản</h1>
                <p className="page-subtitle">
                  Bắt đầu bằng Google Dịch (gTTS) · Ghi âm hồ sơ giọng mẫu để nâng cấp AI Voice Cloning
                </p>

                <div className="two-col">
                  <div className="panel">
                    <div className="panel-header">
                      <h2 className="panel-title">1. Sửa 6 câu chào (Cửa chính / Cửa sau)</h2>
                    </div>
                    <div className="two-col" style={{ marginBottom: 10 }}>
                      <select
                        className="select"
                        value={editPeriod}
                        onChange={(e) => setEditPeriod(e.target.value as TimePeriod)}
                      >
                        <option value="morning">Buổi sáng (5h–11h)</option>
                        <option value="afternoon">Buổi chiều (11h–18h)</option>
                        <option value="evening">Buổi tối (18h–5h)</option>
                      </select>
                      <select
                        className="select"
                        value={editDoor}
                        onChange={(e) => setEditDoor(e.target.value as DoorName)}
                      >
                        <option value="main">Cửa chính</option>
                        <option value="side">Cửa sau</option>
                      </select>
                    </div>
                    <textarea
                      className="textarea"
                      rows={3}
                      value={editText}
                      onChange={(e) => setEditText(e.target.value)}
                      placeholder="Nhập lời chào tiếp thị..."
                    />
                    <div style={{ display: "flex", gap: 10, marginTop: 10 }}>
                      <button className="btn btn-orange" style={{ flex: 1 }} onClick={handleSaveGreeting}>
                        <Save size={16} /> Lưu &amp; Sinh lại .mp3
                      </button>
                      <button
                        className="btn"
                        onClick={() => handleSpeakNow(editText)}
                        title="Phát thử câu này"
                      >
                        <Play size={16} /> Phát thử
                      </button>
                    </div>

                    <hr style={{ border: "none", borderTop: "1px solid var(--admin-border)", margin: "16px 0" }} />

                    <h3 style={{ fontSize: 14, margin: "0 0 8px" }}>Nói ngay câu bất kỳ (Mở rộng tự do)</h3>
                    <div style={{ display: "flex", gap: 8 }}>
                      <input
                        className="input"
                        value={customSpeakText}
                        onChange={(e) => setCustomSpeakText(e.target.value)}
                        placeholder="Nhập câu thông báo / khuyến mãi bất kỳ..."
                      />
                      <button className="btn btn-blue" onClick={() => handleSpeakNow(customSpeakText)}>
                        <Volume2 size={16} /> Phát
                      </button>
                    </div>
                  </div>

                  <div className="panel">
                    <div className="panel-header">
                      <h2 className="panel-title">2. Bộ máy giọng &amp; Ghi âm giọng mẫu</h2>
                    </div>

                    <label style={{ fontSize: 12, color: "var(--admin-muted)", display: "block", marginBottom: 6 }}>
                      Bộ máy giọng AI đang dùng
                    </label>
                    <select
                      className="select"
                      style={{ marginBottom: 14 }}
                      value={profilesData?.engine || "gtts"}
                      onChange={(e) => handleChangeEngine(e.target.value as VoiceEngine)}
                    >
                      <option value="gtts">Google Dịch cơ bản (gTTS — mặc định)</option>
                      <option value="edge_tts">Microsoft Neural (Edge-TTS tiếng Việt)</option>
                      <option value="cloned_voice">Giọng AI nhân bản từ người chỉ định (Voice Cloning)</option>
                    </select>

                    <label style={{ fontSize: 12, color: "var(--admin-muted)", display: "block", marginBottom: 6 }}>
                      Thu 1 bản mẫu 30s–2 phút từ micro Web / iPhone (dùng cho Voice Cloning)
                    </label>
                    <input
                      className="input"
                      style={{ marginBottom: 10 }}
                      value={profileName}
                      onChange={(e) => setProfileName(e.target.value)}
                      placeholder="Tên người mẫu giọng (vd: Giong Chu Nha)"
                    />
                    <button
                      className={`btn ${recording ? "btn-red" : "btn-orange"}`}
                      style={{ width: "100%", marginBottom: 14 }}
                      onClick={handleToggleRecord}
                    >
                      {recording ? <Square size={16} /> : <Mic size={16} />}
                      {recording
                        ? `Đang ghi âm (${String(Math.floor(recSeconds / 60)).padStart(2, "0")}:${String(
                            recSeconds % 60
                          ).padStart(2, "0")}) — Bấm để dừng & lưu`
                        : "Bắt đầu ghi âm mẫu giọng"}
                    </button>

                    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                      {(profilesData?.profiles || []).length === 0 ? (
                        <span className="page-subtitle" style={{ margin: 0 }}>
                          Chưa có hồ sơ giọng mẫu nào trong data/voice_samples/.
                        </span>
                      ) : (
                        profilesData?.profiles.map((p) => (
                          <div
                            key={p.id}
                            style={{
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "space-between",
                              gap: 8,
                              padding: 10,
                              borderRadius: 8,
                              background: "var(--admin-surface-2)",
                              border: "1px solid var(--admin-border)",
                            }}
                          >
                            <div style={{ minWidth: 0 }}>
                              <div style={{ fontWeight: 600, fontSize: 13 }}>{p.display_name}</div>
                              <audio
                                controls
                                src={resolveAssetUrl(p.audio_url)}
                                style={{ height: 28, marginTop: 4, maxWidth: "100%" }}
                              />
                            </div>
                            <button
                              className="icon-btn"
                              onClick={() => handleDeleteProfile(p.id)}
                              title="Xóa hồ sơ"
                            >
                              <Trash2 size={15} />
                            </button>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                </div>
              </>
            )}

            {/* TAB 4: SETTINGS */}
            {tab === "settings" && (
              <>
                <h1 className="page-title">Cài đặt &amp; Kết nối Server</h1>
                <p className="page-subtitle">
                  Hỗ trợ truy cập cùng mạng LAN hoặc từ xa qua Cloudflare Named Tunnel
                </p>

                <div className="panel">
                  <div className="panel-header">
                    <h2 className="panel-title">Địa chỉ Backend API (server-i5)</h2>
                  </div>
                  <p className="page-subtitle" style={{ marginBottom: 10 }}>
                    Để trống nếu mở trực tiếp từ domain Cloudflare / IP của Laptop i5. Điền URL đầy đủ nếu chạy tách riêng.
                  </p>
                  <div style={{ display: "flex", gap: 10 }}>
                    <input
                      className="input"
                      value={serverUrlInput}
                      onChange={(e) => setServerUrlInput(e.target.value)}
                      placeholder="https://smarthome.domain-cua-ban.id.vn (hoặc để trống)"
                    />
                    <button className="btn btn-orange" onClick={handleSaveServerUrl}>
                      Lưu &amp; Kiểm tra
                    </button>
                  </div>
                  {healthResult && (
                    <div style={{ marginTop: 10, fontSize: 13, color: "var(--admin-orange)" }}>
                      {healthResult}
                    </div>
                  )}
                </div>

                <div className="panel">
                  <div className="panel-header">
                    <h2 className="panel-title">
                      <ShieldAlert size={17} /> Ghi chú phiên bản thử nghiệm &amp; Cài trên iPhone
                    </h2>
                  </div>
                  <ul style={{ margin: 0, paddingLeft: 18, color: "var(--admin-muted)", fontSize: 13, lineHeight: 1.7 }}>
                    <li>
                      <b>Cài như App trên iPhone (PWA):</b> Mở link Cloudflare HTTPS trên Safari → bấm nút{" "}
                      <b>Chia sẻ</b> → chọn <b>Thêm vào Màn hình chính (Add to Home Screen)</b>.
                    </li>
                    <li>
                      <b>Bảo mật (Nâng cấp sau):</b> Bản thử nghiệm hiện tạm tắt xác thực để dev/test nhanh. Trước khi chạy thật lâu dài, bật Cloudflare Zero Trust Access hoặc mã PIN trong <code>.env</code>.
                    </li>
                  </ul>
                </div>
              </>
            )}
          </main>
        </div>
      </div>

      {/* Bottom Tab Bar cho iPhone / Mobile */}
      <nav className="mobile-bottom-nav">
        {navItems.map((item) => {
          const IconComp = item.icon;
          return (
            <button
              key={item.id}
              className={`mobile-tab ${tab === item.id ? "active" : ""}`}
              onClick={() => setTab(item.id)}
            >
              <IconComp size={20} strokeWidth={1.7} />
              <span>{item.shortLabel}</span>
            </button>
          );
        })}
      </nav>

      {/* Modal phóng to ảnh toàn cảnh khách */}
      {previewVisitor && (
        <div className="modal-backdrop" onClick={() => setPreviewVisitor(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="panel-header" style={{ marginBottom: 10 }}>
              <h3 className="panel-title">
                Khách vào {doorLabel(previewVisitor.door)} · {previewVisitor.iso_time}
              </h3>
              <button className="icon-btn" onClick={() => setPreviewVisitor(null)}>
                <X size={16} />
              </button>
            </div>
            <img
              src={resolveAssetUrl(previewVisitor.snapshot_url || previewVisitor.crop_url)}
              alt="Ảnh toàn cảnh khách"
              style={{ width: "100%", borderRadius: 8, maxHeight: "70vh", objectFit: "contain" }}
            />
          </div>
        </div>
      )}

      {toastMsg && <div className="toast">{toastMsg}</div>}
    </div>
  );
}
