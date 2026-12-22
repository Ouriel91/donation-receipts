$ErrorActionPreference = 'Stop'
$name = $env:DR_NAME
$tasks = @(Get-ScheduledTask | Where-Object {
    $_.TaskName -like 'DonationReceipts-*' -or
    ($_.Actions.Arguments -match '(?i)\bproduct-?delta\b|\bsrc\.automation\b')
})
$current = $tasks | Where-Object { $_.TaskName -eq $name -and $_.TaskPath -eq '\' }
$conflict = @($tasks | Where-Object {
    ($_.TaskName -ne $name -or $_.TaskPath -ne '\') -and $_.State -ne 'Disabled' -and
    ($_.TaskName -like '*Delta*' -or $_.TaskName -like 'DonationReceipts-UI-*' -or
     ($_.Actions.Arguments -match '(?i)\bproduct-?delta\b|\bsrc\.automation\b'))
}).Count -gt 0
$arguments = '-E -s -B -m src.automation ' + $env:DR_BIND
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
if ($current) {
    if ($current.Actions.Count -ne 1 -or $current.Actions[0].Execute -ne $env:DR_PYTHON -or
        $current.Actions[0].Arguments -ne $arguments -or $current.Actions[0].WorkingDirectory -ne $env:DR_APP -or
        $current.Description -ne ('DonationReceipts UI ' + $env:DR_BIND)) { throw 'Binding mismatch' }
    if ($env:DR_ACTION -ne 'disable') {
        $id = $current.Principal.UserId
        if ($id -notlike 'S-1-*') {
            $id = ([Security.Principal.NTAccount]::new($id)).Translate([Security.Principal.SecurityIdentifier]).Value
        }
        $daily = @($current.Triggers | Where-Object { $_.DaysInterval -eq 1 })
        $login = @($current.Triggers | Where-Object { $_.CimClass.CimClassName -eq 'MSFT_TaskLogonTrigger' })
        $legacy = $current.Triggers.Count -eq 1 -and !$daily[0].Repetition.Interval
        if (!$legacy -and ($current.Triggers.Count -ne 2 -or $login.Count -ne 1 -or !$login[0].Enabled -or
            $login[0].UserId -notin @($identity,$id) -or $daily[0].Repetition.Interval -ne 'PT30M' -or
            $daily[0].Repetition.Duration -ne 'PT23H59M')) { throw 'Unexpected recovery configuration' }
        if ($daily.Count -ne 1 -or
            !$daily[0].Enabled -or $current.Settings.DisallowStartIfOnBatteries -or
            $id -ne [Security.Principal.WindowsIdentity]::GetCurrent().User.Value -or
            $current.Principal.LogonType -ne 'Interactive' -or $current.Principal.RunLevel -ne 'Limited' -or
            $current.Settings.MultipleInstances -ne 'IgnoreNew' -or !$current.Settings.StartWhenAvailable -or
            [Xml.XmlConvert]::ToTimeSpan($current.Settings.ExecutionTimeLimit).TotalHours -ne 2) { throw 'Unexpected task configuration' }
    }
}
if ($env:DR_ACTION -ne 'status' -and $current.State -eq 'Running') { throw 'Busy' }
if ($env:DR_ACTION -eq 'enable') {
    if ($conflict -or !(Test-Path -LiteralPath $env:DR_PYTHON -PathType Leaf)) { throw 'Conflict or missing runtime' }
    $at = [datetime]::ParseExact($env:DR_AT,'HH:mm',[Globalization.CultureInfo]::InvariantCulture)
    $trigger = New-ScheduledTaskTrigger -Daily -At $at
    $pattern = New-ScheduledTaskTrigger -Once -At $at -RepetitionInterval (New-TimeSpan -Minutes 30) -RepetitionDuration (New-TimeSpan -Hours 23 -Minutes 59)
    $trigger.Repetition = $pattern.Repetition
    $trigger = @($trigger, (New-ScheduledTaskTrigger -AtLogOn -User $identity))
    $legacy = $false
    if ($current) {
        Set-ScheduledTask -TaskName $name -TaskPath '\' -Trigger $trigger | Out-Null
        Enable-ScheduledTask -TaskName $name -TaskPath '\' | Out-Null
    } else {
        $action = New-ScheduledTaskAction -Execute $env:DR_PYTHON -Argument $arguments -WorkingDirectory $env:DR_APP
        $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 2) -StartWhenAvailable -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
        Register-ScheduledTask -TaskName $name -TaskPath '\' -Description ('DonationReceipts UI ' + $env:DR_BIND) -Action $action -Trigger $trigger -Settings $settings -Principal $principal | Out-Null
    }
} elseif ($env:DR_ACTION -eq 'disable' -and $current) {
    Disable-ScheduledTask -TaskName $name -TaskPath '\' | Out-Null
}
if ($current -or $env:DR_ACTION -eq 'enable') {
    $current = Get-ScheduledTask -TaskName $name -TaskPath '\'
    $info = $current | Get-ScheduledTaskInfo
}
$enabled = [bool]($current -and $current.State -ne 'Disabled' -and $current.Settings.Enabled)
$daily = $current.Triggers | Where-Object { $_.DaysInterval -eq 1 } | Select-Object -First 1
@{
    legacy = [bool]$legacy
    boundary = if ($daily) { ([datetime]$daily.StartBoundary).ToString('yyyy-MM-dd',[Globalization.CultureInfo]::InvariantCulture) } else { $null }
    exists = [bool]$current
    running = [bool]($current.State -eq 'Running')
    enabled = $enabled
    conflict = [bool]$conflict
    time = if ($daily) { ([datetime]$daily.StartBoundary).ToString('HH:mm') } else { '09:00' }
    next = if ($enabled -and $info.NextRunTime) { $info.NextRunTime.ToString('dd/MM/yyyy HH:mm',[Globalization.CultureInfo]::InvariantCulture) } else { $null }
    last = if ($info.LastRunTime.Year -gt 2000) { $info.LastRunTime.ToString('dd/MM/yyyy HH:mm',[Globalization.CultureInfo]::InvariantCulture) } else { $null }
    code = if ($info.LastRunTime.Year -gt 2000) { $info.LastTaskResult } else { $null }
} | ConvertTo-Json -Compress
