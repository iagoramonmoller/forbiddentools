<#
Gera o executável Windows (PyInstaller, --onedir) da nova interface.
Uso (na raiz do projeto):  powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1 [-Zip] [-Out <pasta>]
Saída: dist\FM_Suite\FM_Suite.exe  (e dist\FM_Suite.zip com -Zip). Requer Python com requirements-build.txt instalado.
#>
param([switch]$Zip, [string]$Out = "")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
python -m pip install -r requirements-build.txt --quiet
if (Test-Path build) { Remove-Item build -Recurse -Force }
if (Test-Path dist\FM_Suite) { Remove-Item dist\FM_Suite -Recurse -Force }
python -m PyInstaller FM_Suite.spec --noconfirm --clean
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou ($LASTEXITCODE)" }
$dir = Join-Path $root "dist\FM_Suite"
if ($Zip) {
    $z = Join-Path $root "dist\FM_Suite.zip"
    if (Test-Path $z) { Remove-Item $z -Force }
    Compress-Archive -Path $dir -DestinationPath $z -CompressionLevel Optimal
    Write-Host ("Zip: {0} ({1:N1} MB)" -f $z, ((Get-Item $z).Length / 1MB))
}
if ($Out) {
    if (Test-Path $Out) { Remove-Item $Out -Recurse -Force }
    Copy-Item $dir $Out -Recurse
    Write-Host "Copiado para $Out"
}
$size = (Get-ChildItem $dir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Pasta: {0} ({1:N1} MB)" -f $dir, $size)
