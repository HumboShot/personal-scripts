<#
.SYNOPSIS
    Weekly RetroArch backup (saves, states, config) to Google Drive.

.DESCRIPTION
    Copies RetroArch save files, save states, config folder and retroarch.cfg
    into a dated snapshot folder inside Google Drive. Keeps the newest $keep
    snapshots and deletes older ones. Appends a line to backup.log per run.

    Snapshot layout:
        <root>\2026-12-06\saves
        <root>\2026-12-06\states
        <root>\2026-12-06\config
        <root>\2026-12-06\retroarch.cfg

.NOTES
    ── SETUP ON A NEW COMPUTER ────────────────────────────────────────────────

    1. Find the RetroArch paths
       In RetroArch: Settings -> Directory. Check "Save Files" and "Save States".
       Set $src below to the folder containing saves\, states\ and config\.
         - Steam:      <SteamLibrary>\steamapps\common\RetroArch
         - Standalone: C:\RetroArch-Win64

    2. Check the Google Drive path
       Set $root below to a folder inside Google Drive for desktop.
         - Mirror mode: e.g. D:\Google Drive\...
         - Stream mode: e.g. G:\My Drive\...
       The folder is created automatically if it doesn't exist.

    3. Save this script
         New-Item -ItemType Directory -Path C:\scripts -Force
         # copy this file to C:\scripts\backup-retroarch.ps1

    4. Test run manually
         powershell -NoProfile -ExecutionPolicy Bypass -File C:\scripts\backup-retroarch.ps1
       Verify <root>\<today>\saves contains your files.

    5. Register the weekly scheduled task (elevated PowerShell)
         $action   = New-ScheduledTaskAction -Execute "powershell.exe" `
                     -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\scripts\backup-retroarch.ps1"
         $trigger  = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 20:00
         $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable
         Register-ScheduledTask -TaskName "RetroArch Backup" -Action $action -Trigger $trigger -Settings $settings

       -StartWhenAvailable: if the PC is off at the scheduled time, it runs at next boot.

    6. Test the scheduled task
         Start-ScheduledTask -TaskName "RetroArch Backup"
         Get-Content "<root>\backup.log" -Tail 1

    ── RESTORE ────────────────────────────────────────────────────────────────

    Close RetroArch, then copy saves\, states\ (and optionally config\ and
    retroarch.cfg) from a snapshot folder back into $src, overwriting.

    ── REMOVE ─────────────────────────────────────────────────────────────────

         Unregister-ScheduledTask -TaskName "RetroArch Backup" -Confirm:$false

    ── NOTES ──────────────────────────────────────────────────────────────────

    - Google Drive only keeps file versions for 30 days / 100 versions, which is
      why this script makes dated snapshots instead of overwriting one folder.
    - system\ (BIOS) is not backed up. Add 'system' to the folder list if you use
      cores that store saves there (e.g. Dolphin, PPSSPP).
    - Running twice on the same day overwrites that day's snapshot.
#>

# ── CONFIG ──────────────────────────────────────────────────────────────────
$src = "G:\SteamLibrary\steamapps\common\RetroArch"   # RetroArch data folder
$root = "D:\Google Drive\Backup\retroarch"             # Backup destination
$keep = 12                                              # Snapshots to keep (~3 months weekly)

# ── BACKUP ──────────────────────────────────────────────────────────────────
$dest = Join-Path $root (Get-Date -Format 'yyyy-MM-dd')
New-Item -ItemType Directory -Path $dest -Force | Out-Null

foreach ($dir in 'saves', 'states', 'config') {
    if (Test-Path "$src\$dir") {
        robocopy "$src\$dir" "$dest\$dir" /E /R:1 /W:1 /NFL /NDL /NP /NJH /NJS | Out-Null
    }
}
Copy-Item "$src\retroarch.cfg" $dest -ErrorAction SilentlyContinue

# ── PRUNE ───────────────────────────────────────────────────────────────────
Get-ChildItem $root -Directory |
Sort-Object Name -Descending |
Select-Object -Skip $keep |
Remove-Item -Recurse -Force

"$(Get-Date -Format s)  Backup -> $dest" | Add-Content "$root\backup.log"