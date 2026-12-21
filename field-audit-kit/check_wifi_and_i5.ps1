# AI Greeter Robot — Robot Tiếp Thị / Lễ Tân Tự Động (SmartHomeSystem · Field Audit Kit)
# Công cụ đo đạc nhanh mang về thực địa (Laptop i5): CPU, RAM, Ổ cứng, Wi-Fi/Ping, Bluetooth & Loa.

param(
    [int]$PingCount = 10
)

$ErrorActionPreference = "SilentlyContinue"
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$reportPath = Join-Path $PSScriptRoot "audit_report_$timestamp.txt"
$lines = New-Object System.Collections.Generic.List[string]

function Add-Line([string]$text) {
    $lines.Add($text)
    Write-Host $text
}

Add-Line "======================================================================"
Add-Line " AI GREETER ROBOT - BAO CAO DO DAC THUC DIA (LAPTOP I5 & WI-FI)"
Add-Line " Thoi gian: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') | May: $env:COMPUTERNAME"
Add-Line "======================================================================"
Add-Line ""

# 1. PHAN CUNG (CPU, RAM, O CUNG)
Add-Line "[1/3] THONG SO PHAN CUNG"
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$os  = Get-CimInstance Win32_OperatingSystem
if ($cpu) {
    Add-Line "  CPU           : $($cpu.Name.Trim())"
    Add-Line "  Nhan / Luong  : $($cpu.NumberOfCores) cores / $($cpu.NumberOfLogicalProcessors) threads (Tai hien tai: $($cpu.LoadPercentage)%)"
}
if ($os) {
    $totalRamGb = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
    $freeRamGb  = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
    $usedPct    = [math]::Round((($totalRamGb - $freeRamGb) / $totalRamGb) * 100, 1)
    Add-Line "  RAM           : Tong $totalRamGb GB | Con trong $freeRamGb GB (Da dung: $usedPct%)"
}
$disks = Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3"
foreach ($d in $disks) {
    $freeGb  = [math]::Round($d.FreeSpace / 1GB, 1)
    $totalGb = [math]::Round($d.Size / 1GB, 1)
    Add-Line "  O cung $($d.DeviceID)      : Con trong $freeGb GB / $totalGb GB"
}
Add-Line ""

# 2. MANG LAN & WI-FI
Add-Line "[2/3] MANG LAN, WI-FI & DO TRE PING"
$netConfigs = Get-NetIPConfiguration | Where-Object { $_.IPv4Address -and $_.NetAdapter.Status -eq "Up" }
$gatewayIp = $null
foreach ($nc in $netConfigs) {
    $ip = ($nc.IPv4Address | Select-Object -First 1).IPAddress
    $gw = ($nc.IPv4DefaultGateway | Select-Object -First 1).NextHop
    $alias = $nc.InterfaceAlias
    $isVirtual = ($alias -match "Radmin|VPN|Tailscale|ZeroTier|vEthernet|VMware|VirtualBox|Loopback") -or ($ip -like "26.*")
    if (-not $gatewayIp -and $gw -and -not $isVirtual) { $gatewayIp = $gw }
    Add-Line "  Card mang     : $alias | IPv4: $ip | Gateway: $gw"
}
if (-not $gatewayIp) {
    foreach ($nc in $netConfigs) {
        $gw = ($nc.IPv4DefaultGateway | Select-Object -First 1).NextHop
        if ($gw) { $gatewayIp = $gw; break }
    }
}

$wlanInfo = netsh wlan show interfaces 2>$null
if ($wlanInfo) {
    $ssid   = ($wlanInfo | Select-String "^\s*SSID\s*:" | Select-Object -First 1).ToString().Split(":", 2)[1].Trim()
    $signal = ($wlanInfo | Select-String "^\s*Signal\s*:" | Select-Object -First 1)
    $radio  = ($wlanInfo | Select-String "^\s*Radio type\s*:" | Select-Object -First 1)
    $chan   = ($wlanInfo | Select-String "^\s*Channel\s*:" | Select-Object -First 1)
    if ($ssid)   { Add-Line "  Wi-Fi SSID    : $ssid" }
    if ($signal) { Add-Line "  Cuong do song : $($signal.ToString().Split(':',2)[1].Trim())" }
    if ($radio)  { Add-Line "  Chuan Wi-Fi   : $($radio.ToString().Split(':',2)[1].Trim())" }
    if ($chan)   { Add-Line "  Kenh (Channel): $($chan.ToString().Split(':',2)[1].Trim())" }
} else {
    Add-Line "  Wi-Fi         : Khong phat hien giao dien Wi-Fi (hoac dang dung day LAN)"
}

if ($gatewayIp) {
    Add-Line "  Dang ping $PingCount goi toi Router ($gatewayIp)..."
    $pings = Test-Connection -ComputerName $gatewayIp -Count $PingCount -ErrorAction SilentlyContinue
    $okCount = ($pings | Measure-Object).Count
    $lossPct = [math]::Round((($PingCount - $okCount) / $PingCount) * 100, 1)
    if ($okCount -gt 0) {
        $stats = $pings | Measure-Object -Property ResponseTime -Minimum -Average -Maximum
        $avgMs = [math]::Round($stats.Average, 1)
        Add-Line "  Ket qua Ping  : Min=$($stats.Minimum)ms | Avg=${avgMs}ms | Max=$($stats.Maximum)ms | Mat goi=${lossPct}%"
    } else {
        Add-Line "  Ket qua Ping  : Khong nhan duoc phan hoi (Mat goi=100%)"
    }
} else {
    Add-Line "  Ket qua Ping  : Khong tim thay Default Gateway"
}
Add-Line ""

# 3. BLUETOOTH & THIET BI AM THANH
Add-Line "[3/3] BLUETOOTH & LOA PHAT AM THANH"
$btDevices = Get-PnpDevice -Class Bluetooth -Status OK -ErrorAction SilentlyContinue | Select-Object -First 8
if ($btDevices) {
    foreach ($bt in $btDevices) {
        Add-Line "  Bluetooth     : $($bt.FriendlyName)"
    }
} else {
    Add-Line "  Bluetooth     : Khong phat hien thiet bi Bluetooth dang hoat dong"
}

$audioDevices = Get-PnpDevice -Class AudioEndpoint -Status OK -ErrorAction SilentlyContinue | Select-Object -First 8
if ($audioDevices) {
    foreach ($au in $audioDevices) {
        Add-Line "  Am thanh      : $($au.FriendlyName)"
    }
} else {
    Add-Line "  Am thanh      : Khong lay duoc danh sach dau ra am thanh"
}

Add-Line ""
Add-Line "======================================================================"
Add-Line " Da luu bao cao tai: $reportPath"
Add-Line "======================================================================"

$lines | Set-Content -Path $reportPath -Encoding UTF8
exit 0
