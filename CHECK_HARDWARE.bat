@echo off
powershell -NoProfile -Command "$c=Get-CimInstance Win32_ComputerSystem; $o=Get-CimInstance Win32_OperatingSystem; Write-Host ('RAM total: {0:N1} GiB; free: {1:N1} GiB' -f ($c.TotalPhysicalMemory/1GB),($o.FreePhysicalMemory/1MB)); Get-CimInstance Win32_Processor | Select-Object Name; Get-CimInstance Win32_VideoController | Select-Object Name; Get-PSDrive C | Select-Object @{Name='Free_GiB';Expression={[math]::Round($_.Free/1GB,1)}}"
pause
