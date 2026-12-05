# Open every terminal needed for the web dashboard, then open the browser.
# Usage (from the repo root, PowerShell):
#   .\scripts\start_web.ps1                 broker + HEAR API + web app
#   .\scripts\start_web.ps1 -Gateway        also the CoreIOT gateway (needs coreiot\.env)
#   .\scripts\start_web.ps1 -Replay         also replay mock data (when there is no board)
param(
	[switch]$Gateway,
	[switch]$Replay,
	[switch]$NoBrowser
)

$root = Split-Path -Parent $PSScriptRoot

function Start-Term($title, $dir, $cmd) {
	Start-Process powershell -WorkingDirectory $dir -ArgumentList @(
		'-NoExit', '-Command',
		"`$Host.UI.RawUI.WindowTitle = '$title'; $cmd"
	)
}

Start-Term 'HEAR broker'   $root                              'python gateway\broker\broker.py'
Start-Sleep -Seconds 2
Start-Term 'HEAR HEAR API' (Join-Path $root 'ai\HEAR')        'python api_server.py'
Start-Term 'HEAR web app'  (Join-Path $root 'webapp\frontend') 'if (-not (Test-Path node_modules)) { npm install }; npm run dev'

if ($Gateway) {
	Start-Term 'HEAR gateway' $root 'python coreiot\coreiot_gateway.py'
}
if ($Replay) {
	Start-Sleep -Seconds 3
	Start-Term 'HEAR replay' $root 'python ai\ml\replay_telemetry.py'
}

if (-not $NoBrowser) {
	Start-Sleep -Seconds 6
	Start-Process 'http://localhost:5173'
}
