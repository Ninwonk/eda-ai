# Make the demo in WSL reachable from the office network.
# Run in an elevated PowerShell on the machine that hosts WSL:
#   powershell -ExecutionPolicy Bypass -File tools\share_lan.ps1
# Run it again after WSL restarts, because the WSL address changes. Undo with -Remove.
param(
    [int[]]$Ports = @(51080, 53100),
    [string]$Distro = "",
    [switch]$Remove
)

$ruleName = "EDA Demo (LAN)"
$me = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "Please run this in PowerShell started with 'Run as administrator'." -ForegroundColor Red
    exit 1
}

if ($Remove) {
    foreach ($port in $Ports) {
        netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=$port | Out-Null
    }
    Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Write-Host "Forwarding and firewall rule removed."
    exit 0
}

$wslArgs = @()
if ($Distro) { $wslArgs += @("-d", $Distro) }
$wslArgs += @("--exec", "hostname", "-I")
$wslIp = ("$(& wsl.exe @wslArgs)".Trim() -split "\s+")[0]
if ($wslIp -notmatch '^\d{1,3}(\.\d{1,3}){3}$') {
    Write-Host "Could not read the WSL address (got '$wslIp'). Start WSL and try again." -ForegroundColor Red
    exit 1
}

# portproxy is implemented by the IP Helper service.
Start-Service iphlpsvc
foreach ($port in $Ports) {
    netsh interface portproxy set v4tov4 listenaddress=0.0.0.0 listenport=$port connectaddress=$wslIp connectport=$port | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Could not forward port $port." -ForegroundColor Red
        exit 1
    }
}

if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $Ports `
        -Action Allow -Profile Domain, Private | Out-Null
}

Write-Host "Forwarding ports $($Ports -join ', ') to WSL at $wslIp."
$failed = $false
foreach ($port in $Ports) {
    $ok = (Test-NetConnection -ComputerName $wslIp -Port $port -WarningAction SilentlyContinue).TcpTestSucceeded
    if (-not $ok) { $failed = $true }
    Write-Host ("  {0}: {1}" -f $port, $(if ($ok) { "demo is answering" } else { "no answer - is the container running?" }))
}
if ($failed) { exit 1 }
