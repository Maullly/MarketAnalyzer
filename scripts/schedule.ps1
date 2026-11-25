<#
.SYNOPSIS
    Zarządza zadaniem Harmonogramu zadań Windows, które codziennie pobiera notowania collectorem.

.DESCRIPTION
    install   - tworzy albo aktualizuje zadanie (codziennie o podanej godzinie, domyślnie 23:00)
    status    - pokazuje stan zadania, ostatnie i następne uruchomienie oraz koniec logu
    run       - uruchamia zadanie od razu (poza harmonogramem)
    uninstall - usuwa zadanie

    Zadanie działa na koncie bieżącego użytkownika, gdy jest on zalogowany, więc nie wymaga hasła
    ani uprawnień administratora. Log trafia do logs\collector.log w katalogu projektu.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\schedule.ps1 install -Time 22:30
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet("install", "status", "run", "uninstall")]
    [string]$Action,

    [ValidatePattern("^([01]\d|2[0-3]):[0-5]\d$")]
    [string]$Time = "23:00"
)

$ErrorActionPreference = "Stop"

$TaskPath = "\MarketAnalyzer\"
$TaskName = "Collector"
$ProjectDir = Split-Path -Parent $PSScriptRoot
$Pythonw = Join-Path $ProjectDir ".venv\Scripts\pythonw.exe"
$LogFile = Join-Path $ProjectDir "logs\collector.log"

function Get-CollectorTask {
    Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue
}

switch ($Action) {
    "install" {
        if (-not (Test-Path $Pythonw)) {
            throw "Nie znaleziono $Pythonw - utwórz środowisko .venv (patrz README)."
        }
        # pythonw nie otwiera okna konsoli, więc uruchomienie w tle nie przeszkadza w pracy.
        $taskAction = New-ScheduledTaskAction -Execute $Pythonw `
            -Argument "-m collector --log-file `"$LogFile`" fetch --trigger schedule" -WorkingDirectory $ProjectDir
        $taskTrigger = New-ScheduledTaskTrigger -Daily -At $Time
        # Uruchomienie pominięte przy wyłączonym komputerze nadrabiane jest przy najbliższej okazji.
        $taskSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
            -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
        $taskPrincipal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

        Register-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -Action $taskAction -Trigger $taskTrigger `
            -Settings $taskSettings -Principal $taskPrincipal -Force `
            -Description "MarketAnalyzer: codzienne pobieranie notowań (python -m collector fetch)." | Out-Null
        Write-Output "Zadanie $TaskPath$TaskName zapisane: codziennie o $Time. Log: $LogFile"
    }
    "status" {
        $task = Get-CollectorTask
        if (-not $task) { Write-Output "Zadanie $TaskPath$TaskName nie istnieje."; break }
        $info = $task | Get-ScheduledTaskInfo
        $trigger = $task.Triggers | Select-Object -First 1
        Write-Output "Stan:                  $($task.State)"
        Write-Output "Godzina uruchamiania:  $(([datetime]$trigger.StartBoundary).ToString('HH:mm'))"
        # Kody wyniku Harmonogramu: 0 - sukces, 1 - collector zgłosił błąd (szczegóły w logu),
        # 267009 - zadanie właśnie działa, 267011 - zadanie nie było jeszcze uruchamiane.
        $result = switch ($info.LastTaskResult) {
            0 { "sukces" }
            1 { "błąd - szczegóły w logu" }
            267009 { "w trakcie" }
            267011 { "jeszcze nie uruchamiane" }
            default { "kod $($info.LastTaskResult)" }
        }
        $lastRun = if ($info.LastTaskResult -eq 267011) { "-" } else { $info.LastRunTime.ToString("yyyy-MM-dd HH:mm") }
        Write-Output "Ostatnie uruchomienie: $lastRun  ($result)"
        Write-Output "Następne uruchomienie: $($info.NextRunTime.ToString('yyyy-MM-dd HH:mm'))"
        if (Test-Path $LogFile) {
            Write-Output "`nOstatnie wpisy logu ($LogFile):"
            Get-Content $LogFile -Tail 12 -Encoding UTF8
        }
    }
    "run" {
        if (-not (Get-CollectorTask)) { throw "Zadanie nie istnieje - najpierw: schedule.ps1 install" }
        Start-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName
        Write-Output "Zadanie uruchomione. Wynik sprawdzisz poleceniem: schedule.ps1 status"
    }
    "uninstall" {
        if (Get-CollectorTask) {
            Unregister-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -Confirm:$false
            Write-Output "Zadanie $TaskPath$TaskName usunięte."
        } else {
            Write-Output "Zadanie $TaskPath$TaskName nie istnieje."
        }
    }
}
