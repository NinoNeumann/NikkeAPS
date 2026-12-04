$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv\Scripts\python.exe'
& $python -c 'import struct, sys; sys.exit(0 if sys.platform == "win32" and struct.calcsize("P") == 8 else 1)'
if ($LASTEXITCODE -ne 0) { throw 'A Windows x64 virtual environment is required.' }
$buildRoot = Join-Path $repo 'outputs\portable-build'
$dist = Join-Path $repo 'outputs\portable'
New-Item -ItemType Directory -Force -Path $buildRoot, $dist | Out-Null
Push-Location $repo
try {
    & $python -m PyInstaller --noconfirm --onedir --windowed --name NikkeAPS `
        --distpath $dist --workpath (Join-Path $buildRoot 'work') --specpath $buildRoot `
        --paths (Join-Path $repo 'src') `
        --add-data ((Join-Path $repo 'src/nikkeaps/resources') + ':nikkeaps/resources') `
        --collect-data rapidocr desktop_app.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }

    $bundle = Join-Path $dist 'NikkeAPS'
    Copy-Item -LiteralPath '练度模板.xlsx', '启动设置示例.json', 'README.md' -Destination $bundle
    $bundleDocs = New-Item -ItemType Directory -Path (Join-Path $bundle 'docs') -Force
    Copy-Item -LiteralPath 'docs/首次使用说明.txt' -Destination $bundleDocs.FullName
    $equipment = Get-ChildItem -Path 'outputs/game_assets/*/07_装备图标/装备图标_72张.zip' -File |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($equipment) { Copy-Item -LiteralPath $equipment.FullName -Destination $bundle }
    $zip = Join-Path $dist 'NikkeAPS-Windows-x64.zip'
    Compress-Archive -Path $bundle -DestinationPath $zip -Force
    Get-FileHash -LiteralPath $zip -Algorithm SHA256
} finally {
    Pop-Location
}
