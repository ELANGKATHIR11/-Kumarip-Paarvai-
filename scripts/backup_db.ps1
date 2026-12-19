# KKH-25 Automated PostgreSQL Backup (Windows PowerShell, 7-day retention)
param(
    [string]$BackupDir = ".\backups",
    [int]$RetentionDays = 7,
    [string]$DbUser = "kkh25",
    [string]$DbName = "kkh25"
)

New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$outFile = Join-Path $BackupDir "kkh25_$stamp.sql"

docker exec kkh25-db pg_dump -U $DbUser $DbName | Out-File -FilePath $outFile -Encoding utf8
Compress-Archive -Path $outFile -DestinationPath "$outFile.zip" -Force
Remove-Item $outFile -Force

Get-ChildItem -Path $BackupDir -Filter "kkh25_*.sql.zip" |
    Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$RetentionDays) } |
    Remove-Item -Force

Write-Host "Backup written: $outFile.zip"
