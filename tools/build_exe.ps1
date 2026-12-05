<#
Gera os executáveis Windows (PyInstaller, --onedir): a suite (FM_Suite) e, com -Patcher, o aplicador de patch (FM_Patcher).
Uso (na raiz do projeto):
  powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1 [-Patcher] [-Zip] [-Out <pasta>] [-PatcherOut <pasta>]
Saída: dist\FM_Suite\FM_Suite.exe; com -Patcher também dist\FM_Patcher\FM_Patcher.exe, copiado para
dist\FM_Suite\Aplicador (é de lá que a suite o copia ao lado do patch exportado). -Zip gera dist\FM_Suite.zip e
dist\FM_Patcher.zip. -PatcherOut copia o aplicador sozinho (para distribuir aos jogadores).
Requer Python com requirements-build.txt instalado.
#>
param([switch]$Patcher, [switch]$Zip, [string]$Out = "", [string]$PatcherOut = "")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
python -m pip install -r requirements-build.txt --quiet
if (Test-Path build) { Remove-Item build -Recurse -Force }
if (Test-Path dist\FM_Suite) { Remove-Item dist\FM_Suite -Recurse -Force }
if ($Patcher -and (Test-Path dist\FM_Patcher)) { Remove-Item dist\FM_Patcher -Recurse -Force }
if ($Patcher) {
    python -m PyInstaller FM_Patcher.spec --noconfirm --clean
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller (aplicador) falhou ($LASTEXITCODE)" }
}
python -m PyInstaller FM_Suite.spec --noconfirm --clean
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou ($LASTEXITCODE)" }
$dir = Join-Path $root "dist\FM_Suite"
$pdir = Join-Path $root "dist\FM_Patcher"
if ($Patcher) {
    Copy-Item $pdir (Join-Path $dir "Aplicador") -Recurse
    Write-Host "Aplicador copiado para $dir\Aplicador"
}
function Zip-Dir($src, $name) {
    $z = Join-Path $root "dist\$name"
    if (Test-Path $z) { Remove-Item $z -Force }
    Compress-Archive -Path $src -DestinationPath $z -CompressionLevel Optimal
    Write-Host ("Zip: {0} ({1:N1} MB)" -f $z, ((Get-Item $z).Length / 1MB))
}
if ($Zip) {
    Zip-Dir $dir "FM_Suite.zip"
    if ($Patcher) { Zip-Dir $pdir "FM_Patcher.zip" }
}
if ($Out) {
    if (Test-Path $Out) { Remove-Item $Out -Recurse -Force }
    Copy-Item $dir $Out -Recurse
    Write-Host "Copiado para $Out"
}
if ($Patcher -and $PatcherOut) {
    if (Test-Path $PatcherOut) { Remove-Item $PatcherOut -Recurse -Force }
    Copy-Item $pdir $PatcherOut -Recurse
    Write-Host "Aplicador copiado para $PatcherOut"
}
$size = (Get-ChildItem $dir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Pasta: {0} ({1:N1} MB)" -f $dir, $size)
if ($Patcher) {
    $ps = (Get-ChildItem $pdir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
    Write-Host ("Aplicador: {0} ({1:N1} MB)" -f $pdir, $ps)
}
