$raiz = Split-Path -Parent $PSScriptRoot
$script = Join-Path $raiz "scripts\ejecutar_datalake_nocturno.ps1"
$nombre = "Datalake-Nocturna"

$accion = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`""

$disparador = New-ScheduledTaskTrigger -Daily -At 00:00

$configuracion = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable

$principal = New-ScheduledTaskPrincipal `
    -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName $nombre `
    -Action $accion `
    -Trigger $disparador `
    -Settings $configuracion `
    -Principal $principal `
    -Description "Consulta nocturna del Data Lake de 00:00 a 03:00" `
    -Force | Out-Null

$tarea = Get-ScheduledTask -TaskName $nombre

Write-Host "Tarea: $($tarea.TaskName) | Estado: $($tarea.State)"
Write-Host "Inicio diario: $($tarea.Triggers[0].StartBoundary)"
Write-Host "Instancias simultáneas: $($tarea.Settings.MultipleInstances)"
