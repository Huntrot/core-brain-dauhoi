const path = require("path");

module.exports = {
  apps: [
    {
      name: "dauhoi-be",
      cwd: __dirname,
      script: path.join(__dirname, "main.py"),
      interpreter: path.join(__dirname, "venv", "Scripts", "python.exe"),
      interpreter_args: "-X utf8 -u",
      exec_mode: "fork",
      instances: 1,
      autorestart: true,
      watch: false,
      windowsHide: true,
      min_uptime: "10s",
      max_restarts: 5,
      restart_delay: 4000,
      env: {
        PYTHONUTF8: "1",
        PYTHONIOENCODING: "utf-8",
        PYTHONUNBUFFERED: "1",
      },
    },
  ],
};
