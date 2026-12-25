# Bring the demo back automatically after Windows restarts.
# Run once in an elevated PowerShell on the machine that hosts WSL:
#   powershell -ExecutionPolicy Bypass -File tools\autostart.ps1 -Install
# Undo with -Remove. Without a switch it is the background job the task runs:
# it keeps WSL alive (Docker then restarts the container by itself) and points
# the LAN port forwarding at the current WSL address whenever that changes.
param(
    [string]$Distro = "Ubuntu-26.04",
    [switch]$Install,
    [switch]$Remove
)

$taskName = "EDA Demo Autostart"
$logFile = Join-Path $env:LOCALAPPDATA "eda-demo-autostart.log"
$shareScript = Join-Path $PSScriptRoot "share_lan.ps1"

function Write-Log([string]$Message) {
    "{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $Message | Add-Content -Path $logFile -Encoding UTF8
}

if ($Install -or $Remove) {
    $me = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Write-Host "Please run this in PowerShell started with 'Run as administrator'." -ForegroundColor Red
        exit 1
    }
}

if ($Remove) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Autostart removed. Port forwarding is unchanged (share_lan.ps1 -Remove undoes it)."
    exit 0
}

if ($Install) {
    # WSL distros belong to one Windows account, so the task must run as it.
    wsl.exe -d $Distro --exec true | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "This Windows account ($env:USERNAME) has no WSL distro named '$Distro'. Check 'wsl -l' and pass -Distro." -ForegroundColor Red
        exit 1
    }
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Distro `"$Distro`""
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $taskName -Force -ErrorAction Stop `
        -Action (New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arguments) `
        -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $user) `
        -Principal (New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest) `
        -Settings $settings | Out-Null
    Start-ScheduledTask -TaskName $taskName
    Write-Host "Autostart installed for $user and started. Log: $logFile"
    exit 0
}

Write-Log "started for $Distro"
$keepAlive = $null
$sharedIp = ""
while ($true) {
    if ($null -eq $keepAlive -or $keepAlive.HasExited) {
        $keepAlive = Start-Process wsl.exe -ArgumentList "-d $Distro --exec sleep infinity" -WindowStyle Hidden -PassThru
        Write-Log "WSL keep-alive started"
        Start-Sleep -Seconds 10
    }
    $wslIp = ("$(wsl.exe -d $Distro --exec hostname -I)".Trim() -split "\s+")[0]
    if ($wslIp -and $wslIp -ne $sharedIp) {
        # Fails until the container answers; the next round then retries.
        powershell.exe -NoProfile -ExecutionPolicy Bypass -File $shareScript -Distro $Distro | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $sharedIp = $wslIp
            Write-Log "sharing the demo at $wslIp"
        } else {
            Write-Log "demo is not answering yet at $wslIp"
        }
    }
    Start-Sleep -Seconds 20
}
