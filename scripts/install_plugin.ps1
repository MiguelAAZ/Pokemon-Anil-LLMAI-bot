param(
    [string]$GameDir = "E:\PokemonAñil IA\Pokemon Anil v4.14"
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$SourcePlugin = Join-Path $RepoRoot "plugin\AnilAIBridge"
$DestPlugin = Join-Path $GameDir "Plugins\AnilAIBridge"
$RxData = Join-Path $GameDir "Data\PluginScripts.rxdata"
$RxDataBak = Join-Path $GameDir "Data\PluginScripts.rxdata.bak"

if (-not (Test-Path $GameDir)) {
    throw "No se encuentra la carpeta del juego: $GameDir"
}

if (-not (Test-Path $SourcePlugin)) {
    throw "No se encuentra el plugin origen: $SourcePlugin"
}

if ((Test-Path $RxData) -and (-not (Test-Path $RxDataBak))) {
    Copy-Item -Path $RxData -Destination $RxDataBak -Force
    Write-Host "[OK] Respaldo creado: $RxDataBak"
} elseif (Test-Path $RxDataBak) {
    Write-Host "[OK] Respaldo existente conservado: $RxDataBak"
}

New-Item -ItemType Directory -Force -Path $DestPlugin | Out-Null
Copy-Item -Path (Join-Path $SourcePlugin "*") -Destination $DestPlugin -Recurse -Force
Write-Host "[OK] Plugin instalado en: $DestPlugin"

Write-Host ""
Write-Host "SIGUIENTE PASO (solo la primera vez o tras editar el plugin Ruby):"
Write-Host "  1. Ejecuta una vez: `"$GameDir\Game.exe`" debug"
Write-Host "     (Essentials recompilara Data\PluginScripts.rxdata al iniciar)."
Write-Host "  2. Cierra el juego cuando aparezca la pantalla de titulo."
Write-Host "  3. A partir de ahi, abre SIEMPRE Game.exe normal (sin 'debug')"
Write-Host "     para mantener activos los Level Caps del juego."
