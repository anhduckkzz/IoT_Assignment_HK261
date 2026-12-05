# Checks why the board cannot reach the MQTT broker on this laptop.
#   .\scripts\check_board_link.ps1               just report
#   .\scripts\check_board_link.ps1 -Fix          also open port 1883 (run PowerShell as Administrator)
#   .\scripts\check_board_link.ps1 -BoardIp 10.252.13.3   also ping the board
param([switch]$Fix, [string]$BoardIp = '')

function Show($ok, $text) { if ($ok) { Write-Host "[ OK ] $text" -ForegroundColor Green } else { Write-Host "[FAIL] $text" -ForegroundColor Red } }

$wifi = Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias 'Wi-Fi*' -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike '169.254.*' } | Select-Object -First 1
Show ($null -ne $wifi) ("Wi-Fi IPv4: " + $(if ($wifi) { $wifi.IPAddress } else { 'none (not connected?)' }))
$ssid = (netsh wlan show interfaces | Select-String '^\s*SSID\s*:\s*(.+)$' | ForEach-Object { $_.Matches[0].Groups[1].Value.Trim() } | Select-Object -First 1)
Write-Host "       WiFi name: $ssid   (the board must use the same name, 2.4 GHz)"

$profile = Get-NetConnectionProfile | Where-Object { $_.InterfaceAlias -like 'Wi-Fi*' } | Select-Object -First 1
if ($profile) { Show ($profile.NetworkCategory -eq 'Private') ("Network profile: " + $profile.NetworkCategory + " (Public blocks incoming connections by default)") }

$listen = Get-NetTCPConnection -LocalPort 1883 -State Listen -ErrorAction SilentlyContinue
Show ($null -ne $listen) ("Broker listening on port 1883: " + $(if ($listen) { ($listen | ForEach-Object { $_.LocalAddress }) -join ', ' } else { 'no, start the task HEAR: broker' }))
if ($listen -and -not ($listen | Where-Object { $_.LocalAddress -in '0.0.0.0', '::' })) { Show $false 'Broker only listens on localhost, set MQTT_BROKER_BIND_HOST=0.0.0.0' }

$rule = Get-NetFirewallPortFilter -Protocol TCP -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -eq '1883' } | Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' }
Show ($null -ne $rule) "Firewall rule allowing inbound TCP 1883"

if ($wifi) {
  $t = Test-NetConnection -ComputerName $wifi.IPAddress -Port 1883 -WarningAction SilentlyContinue
  Show $t.TcpTestSucceeded ("Connect to " + $wifi.IPAddress + ":1883 from this laptop")
}
if ($BoardIp) { Show (Test-Connection -ComputerName $BoardIp -Count 2 -Quiet) "Ping board $BoardIp (a failure can also mean the router isolates WiFi clients)" }

if ($Fix) {
  $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
  if (-not $admin) { Write-Host 'Run PowerShell as Administrator for -Fix.' -ForegroundColor Yellow; exit 1 }
  if (-not $rule) { New-NetFirewallRule -DisplayName 'HEAR MQTT 1883' -Direction Inbound -Protocol TCP -LocalPort 1883 -Action Allow -Profile Any | Out-Null; Write-Host 'Added firewall rule HEAR MQTT 1883.' }
  if ($profile -and $profile.NetworkCategory -ne 'Private') { Set-NetConnectionProfile -InterfaceIndex $profile.InterfaceIndex -NetworkCategory Private; Write-Host 'Set the WiFi network profile to Private.' }
  Write-Host 'Done. Restart the board and look for [MQTT] Success.'
}
if ($wifi) { Write-Host ""; Write-Host ("Board config portal (192.168.4.1): Server = " + $wifi.IPAddress + "  Port = 1883") -ForegroundColor Cyan }
