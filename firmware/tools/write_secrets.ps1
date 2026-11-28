# Writes include/secrets.h for the Windows Mobile Hotspot setup, so no value has
# to be copied by hand. Reads the hotspot name and password from Windows and the
# token from server/.env. Prints neither the password nor the token.
#
#   powershell -ExecutionPolicy Bypass -File C:\kehkey\firmware\tools\write_secrets.ps1
param(
    [string]$OutFile = (Join-Path $PSScriptRoot '..\include\secrets.h')
)
$ErrorActionPreference = 'Stop'

[void][Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime]
[void][Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager, Windows.Networking.NetworkOperators, ContentType = WindowsRuntime]

$connection = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
if ($null -eq $connection) { throw 'This PC has no internet connection to share.' }
$hotspot = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($connection)
if ("$($hotspot.TetheringOperationalState)" -ne 'On') { throw 'Turn on Mobile hotspot in Windows Settings first.' }
$accessPoint = $hotspot.GetCurrentAccessPointConfiguration()

$address = Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -like '192.168.137.*' } | Select-Object -First 1
if ($null -eq $address) { throw 'No hotspot address (192.168.137.x) found.' }

$envFile = Join-Path $PSScriptRoot '..\..\server\.env'
function Read-EnvValue([string]$name) {
    $match = Select-String -Path $envFile -Pattern "^$name=(.*)$" | Select-Object -First 1
    if ($match) { $match.Matches[0].Groups[1].Value.Trim() }
}
$token = Read-EnvValue 'APP_TOKEN'
if (-not $token) { throw 'APP_TOKEN not found in server/.env. Run: python -m app init' }
$port = Read-EnvValue 'APP_PORT'
if (-not $port) { $port = '8000' }

function ConvertTo-CText([string]$text) { $text.Replace('\', '\\').Replace('"', '\"') }

$url = "http://$($address.IPAddress):$port"
$lines = @(
    '// Written by tools/write_secrets.ps1. Ignored by git.'
    '#pragma once'
    ''
    ('#define WIFI_SSID "{0}"' -f (ConvertTo-CText $accessPoint.Ssid))
    ('#define WIFI_PASSWORD "{0}"' -f (ConvertTo-CText $accessPoint.Passphrase))
    ('#define SERVER_URL "{0}"' -f $url)
    ('#define SERVER_TOKEN "{0}"' -f (ConvertTo-CText $token))
)
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutFile)
[IO.File]::WriteAllText($target, ($lines -join "`n") + "`n")   # UTF-8, no BOM

Write-Output "Wrote $target"
Write-Output "  Wi-Fi network : $($accessPoint.Ssid)"
Write-Output "  Server        : $url"
Write-Output "  Password and token filled in (not shown)."
Write-Output "  Hotspot band  : $($accessPoint.Band)  (the ESP32 needs 2.4 GHz)"
