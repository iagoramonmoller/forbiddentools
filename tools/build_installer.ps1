<#
Gera o instalador do Windows (Inno Setup 6): dist\installer\ForbiddenTools-Setup-<versão>.exe  (+ SHA256 em ForbiddenTools-Setup-<versão>.exe.sha256)
Uso (na raiz do projeto):
  powershell -ExecutionPolicy Bypass -File tools\build_installer.ps1 [-SkipBuild]
Sem -SkipBuild primeiro refaz o app (tools\build_exe.ps1 -Patcher). A versão vem de services\version.py.
Requer o Inno Setup 6 (winget install JRSoftware.InnoSetup --scope user).
#>
param([switch]$SkipBuild)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$ver = (python -c "from services.version import SUITE_VERSION as v; print(v)").Trim()
if (-not $ver) { throw "Não consegui ler a versão de services\version.py" }
$candidates = @(
    (Get-Command ISCC.exe -ErrorAction SilentlyContinue | ForEach-Object Source),
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { $_ -and (Test-Path $_) }
$iscc = $candidates | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 não encontrado (winget install JRSoftware.InnoSetup --scope user)" }
if (-not $SkipBuild) {
    & (Join-Path $PSScriptRoot "build_exe.ps1") -Patcher
    if ($LASTEXITCODE -ne 0) { throw "build_exe.ps1 falhou ($LASTEXITCODE)" }
}
if (-not (Test-Path "dist\FM_Suite\FM_Suite.exe")) { throw "dist\FM_Suite\FM_Suite.exe não existe: rode sem -SkipBuild" }
& $iscc "/DAppVersion=$ver" "installer\ForbiddenTools.iss"
if ($LASTEXITCODE -ne 0) { throw "ISCC falhou ($LASTEXITCODE)" }
$out = Join-Path $root "dist\installer\ForbiddenTools-Setup-$ver.exe"
$hash = (Get-FileHash $out -Algorithm SHA256).Hash.ToLower()
"$hash *ForbiddenTools-Setup-$ver.exe" | Set-Content -Encoding ascii "$out.sha256"
Write-Host ("Instalador: {0} ({1:N1} MB)`nSHA-256: {2}" -f $out, ((Get-Item $out).Length / 1MB), $hash)
