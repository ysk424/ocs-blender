param(
    [string]$BlenderExecutable = "C:\Users\azoo\git\build_windows_Release_x64_vc17_Release\bin\blender.exe",
    [switch]$NoSplitPlatforms
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$DistDir = Join-Path $ProjectRoot "DIST"

if (-not (Test-Path -LiteralPath $BlenderExecutable)) {
    throw "Blender executable not found: $BlenderExecutable"
}

New-Item -ItemType Directory -Force -Path $DistDir | Out-Null

Write-Host "=== OCS extension build ==="
Write-Host "Source : $ProjectRoot"
Write-Host "Output : $DistDir"
Write-Host "Blender: $BlenderExecutable"

$args = @(
    "--command", "extension", "build",
    "--source-dir", $ProjectRoot,
    "--output-dir", $DistDir,
    "--verbose"
)
if (-not $NoSplitPlatforms) {
    $args += "--split-platforms"
}

& $BlenderExecutable @args
if ($LASTEXITCODE -ne 0) {
    throw "blender extension build failed (exit $LASTEXITCODE)"
}

Write-Host "=== validate ==="
& $BlenderExecutable --command extension validate $ProjectRoot
if ($LASTEXITCODE -ne 0) {
    throw "blender extension validate failed (exit $LASTEXITCODE)"
}

Write-Host "=== DIST contents ==="
Get-ChildItem -LiteralPath $DistDir -Filter "*.zip" | ForEach-Object {
    Write-Host ("  {0}  ({1:N0} bytes)" -f $_.Name, $_.Length)
}
Write-Host "OCS DIST build complete."
