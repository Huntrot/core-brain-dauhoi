# AI Greeter Robot — SmartHomeSystem (Field Audit Kit)
# Kiem tra ket noi RTSP (port 554) tu Laptop i5 toi Camera IMOU & Dau ghi camera co dinh,
# dong thoi quet nhanh cac thiet bi dang mo port 554 trong mang LAN hien tai.

param(
    [int]$TimeoutMs = 800,
    [switch]$SkipLanScan
)

$ErrorActionPreference = "SilentlyContinue"
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$reportPath = Join-Path $PSScriptRoot "camera_audit_$timestamp.txt"
$lines = New-Object System.Collections.Generic.List[string]

function Add-Line([string]$text) {
    $lines.Add($text)
    Write-Host $text
}

function Test-TcpPort([string]$Ip, [int]$Port, [int]$Timeout) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect($Ip, $Port, $null, $null)
        $wait = $iar.AsyncWaitHandle.WaitOne($Timeout, $false)
        if ($wait -and $client.Connected) {
            $client.EndConnect($iar)
            return $true
        }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

Add-Line "======================================================================"
Add-Line " AI GREETER ROBOT - KIEM TRA KET NOI CAMERA RTSP (PORT 554)"
Add-Line " Thoi gian: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') | May: $env:COMPUTERNAME"
Add-Line "======================================================================"
Add-Line ""

# 1. XAC DINH IP & MANG LAN HIEN TAI (BO QUA RADMIN VPN / CARD AO)
$localIp = $null
$subnetPrefix = $null
$netConfigs = Get-NetIPConfiguration | Where-Object { $_.IPv4Address -and $_.NetAdapter.Status -eq "Up" }
foreach ($nc in $netConfigs) {
    $ip = ($nc.IPv4Address | Select-Object -First 1).IPAddress
    $alias = $nc.InterfaceAlias
    $isVirtual = ($alias -match "Radmin|VPN|Tailscale|ZeroTier|vEthernet|VMware|VirtualBox|Loopback") -or ($ip -like "26.*")
    if (-not $isVirtual) {
        $localIp = $ip
        $parts = $ip.Split(".")
        if ($parts.Length -eq 4) { $subnetPrefix = "$($parts[0]).$($parts[1]).$($parts[2])" }
        Add-Line "[INFO] Card mang vat ly : $alias | IP Server: $ip"
        break
    }
}
Add-Line ""

# 2. KIEM TRA 2 THIET BI CAMERA DA TIM THAY TRONG SAMPLES
Add-Line "[1/2] KIEM TRA 2 CAMERA TRONG CAU HINH MAU (PORT 554)"
$knownTargets = @(
    @{
        Name = "Camera Wi-Fi IMOU (samples/MyLongAI-cameraAI_Vision)"
        Ip   = "192.168.0.100"
        Port = 554
        Rtsp = "rtsp://admin:L2749835@192.168.0.100:554/cam/realmonitor?channel=1&subtype=1"
    },
    @{
        Name = "Dau ghi DVR/NVR nhieu kenh (samples/camera-relay-server)"
        Ip   = "192.168.1.199"
        Port = 554
        Rtsp = "rtsp://admin:admin%40123@192.168.1.199:554/cam/realmonitor?channel=2&subtype=1 (hoac channel=4)"
    }
)

$onlineCount = 0
foreach ($t in $knownTargets) {
    $ok = Test-TcpPort -Ip $t.Ip -Port $t.Port -Timeout $TimeoutMs
    if ($ok) {
        $onlineCount++
        Add-Line "  [ONLINE ] $($t.Name)"
        Add-Line "            IP: $($t.Ip):$($t.Port) -> KET NOI DUOC!"
        Add-Line "            RTSP: $($t.Rtsp)"
    } else {
        Add-Line "  [OFFLINE] $($t.Name)"
        Add-Line "            IP: $($t.Ip):$($t.Port) -> Khong phan hoi (tat dien, doi IP hoac khac mang)"
    }
}
Add-Line ""

# 3. QUET NHANH BANG ARP / LAN DE TIM CAMERA NEU BI DOI IP (DHCP)
if (-not $SkipLanScan -and $subnetPrefix) {
    Add-Line "[2/2] QUET NHANH THIET BI DANG MO PORT 554 TRONG MANG $subnetPrefix.x"
    $candidates = New-Object System.Collections.Generic.HashSet[string]

    # Lay danh sach IP dang hoat dong trong bang ARP cua Windows
    $neighbors = Get-NetNeighbor -AddressFamily IPv4 | Where-Object {
        $_.IPAddress -like "$subnetPrefix.*" -and $_.State -in @("Reachable", "Stale", "Delay", "Probe")
    }
    foreach ($n in $neighbors) { [void]$candidates.Add($n.IPAddress) }

    # Bo sung them dai pho bien tu .100 den .120 (hay duoc Router cap cho Camera)
    100..120 | ForEach-Object { [void]$candidates.Add("$subnetPrefix.$_") }

    $foundIps = New-Object System.Collections.Generic.List[string]
    foreach ($ip in ($candidates | Sort-Object)) {
        if ($ip -eq $localIp) { continue }
        if (Test-TcpPort -Ip $ip -Port 554 -Timeout 250) {
            $foundIps.Add($ip)
            Add-Line "  [PHAT HIEN CAMERA] IP: $ip dang mo cong RTSP 554!"
        }
    }

    if ($foundIps.Count -eq 0) {
        Add-Line "  Khong phat hien them thiet bi nao mo port 554 trong danh sach quet nhanh."
        Add-Line "  (Goi y: Mo trang Router http://$subnetPrefix.1 -> xem danh sach DHCP Clients de lay IP chinh xac cua Camera.)"
    }
} else {
    Add-Line "[2/2] Bo qua quet mang LAN."
}

Add-Line ""
Add-Line "======================================================================"
Add-Line " TONG KET: $onlineCount / $($knownTargets.Count) camera mau dang ONLINE."
Add-Line " Da luu bao cao tai: $reportPath"
Add-Line "======================================================================"

$lines | Set-Content -Path $reportPath -Encoding UTF8
exit 0
