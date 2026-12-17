[CmdletBinding()]
param (
    [string]$ProjectDir = "C:\Users\Mark Computer\projects\n_logi_pro",
    [string]$BackupDir = "C:\Users\Mark Computer\projects\n_logi_pro\backups",
    [string]$ContainerDbPath = "/app/data/n_logi_pro.db",
    [int]$RetentionDays = 14,
    [int]$MinKeepCount = 5
)

$ErrorActionPreference = "Stop"

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Write-Output "[$stamp] [$Level] $Message"
}

if (-not (Test-Path -Path $ProjectDir)) {
    throw "Dossier projet introuvable : $ProjectDir"
}

New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$tmpContainerPath = "/tmp/n_logi_pro_backup_$timestamp.db"
$finalBackupName = "n_logi_pro_$timestamp.db"
$finalBackupPath = Join-Path -Path $BackupDir -ChildPath $finalBackupName
$logFilePath = Join-Path -Path $BackupDir -ChildPath "backup.log"

$runScript = {
    Set-Location -Path $ProjectDir
    Write-Log "Demarrage de la sauvegarde SQLite depuis $ContainerDbPath..."

    $pyBackupCmd = "import sqlite3; src=sqlite3.connect('$ContainerDbPath'); dst=sqlite3.connect('$tmpContainerPath'); src.backup(dst); dst.close(); src.close(); print('BACKUP_SNAPSHOT_OK')"
    $backupOut = docker compose exec -T backend python -c $pyBackupCmd 2>&1
    if ($LASTEXITCODE -ne 0 -or (($backupOut -join "`n") -notmatch "BACKUP_SNAPSHOT_OK")) {
        throw "Echec de la creation du snapshot SQLite : $($backupOut -join ' | ')"
    }

    Write-Log "Copie de $tmpContainerPath vers $finalBackupPath..."
    $prevErrPref = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        $cpOut = docker compose cp "backend:$tmpContainerPath" "$finalBackupPath" 2>&1
        $cpExit = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevErrPref
    }

    if ($cpExit -ne 0 -or -not (Test-Path -Path $finalBackupPath)) {
        throw "Echec de la copie de la sauvegarde vers l'hote : $($cpOut -join ' | ')"
    }

    docker compose exec -T backend rm -f $tmpContainerPath | Out-Null

    $fileInfo = Get-Item -Path $finalBackupPath
    if ($fileInfo.Length -le 0) {
        throw "Le fichier de sauvegarde est vide : $finalBackupPath"
    }

    Write-Log "Verification de l'integrite (PRAGMA integrity_check)..."
    $pyCheckCmd = "import sqlite3; c=sqlite3.connect('/bkp/$finalBackupName'); print(c.execute('PRAGMA integrity_check').fetchone()[0]); c.close()"
    try {
        $ErrorActionPreference = "Continue"
        $checkOut = docker compose run --rm --no-deps -v "${BackupDir}:/bkp" backend python -c $pyCheckCmd 2>&1
        $checkExit = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevErrPref
    }

    if ($checkExit -ne 0 -or (($checkOut -join "`n") -notmatch "\bok\b")) {
        throw "Echec du controle d'integrite sur $finalBackupName : $($checkOut -join ' | ')"
    }

    Write-Log "Integrite validee (ok) - Taille : $($fileInfo.Length) octets."

    $cutoffDate = (Get-Date).AddDays(-$RetentionDays)
    $allBackups = Get-ChildItem -Path $BackupDir -Filter "n_logi_pro_*.db" |
        Sort-Object -Property LastWriteTime -Descending

    $index = 0
    $deletedCount = 0
    foreach ($bkp in $allBackups) {
        $index++
        if ($index -gt $MinKeepCount -and $bkp.LastWriteTime -lt $cutoffDate) {
            Remove-Item -Path $bkp.FullName -Force
            $deletedCount++
            Write-Log "Ancienne sauvegarde supprimee : $($bkp.Name)"
        }
    }

    Write-Log "Retention terminee : $deletedCount fichier(s) supprime(s), $(@($allBackups).Count - $deletedCount) conserve(s)."
}

try {
    & $runScript 2>&1 | Tee-Object -FilePath $logFilePath -Append
}
catch {
    $errMsg = "ERREUR : $($_.Exception.Message)"
    Write-Log $errMsg "ERROR" | Tee-Object -FilePath $logFilePath -Append
    exit 1
}
