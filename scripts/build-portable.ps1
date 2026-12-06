param([string]$OutputDirectory = 'outputs\portable')

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv\Scripts\python.exe'
& $python -c 'import struct, sys; sys.exit(0 if sys.platform == "win32" and struct.calcsize("P") == 8 else 1)'
if ($LASTEXITCODE -ne 0) { throw 'A Windows x64 virtual environment is required.' }
$buildRoot = Join-Path $repo 'outputs\portable-build'
$dist = [IO.Path]::GetFullPath($OutputDirectory, $repo)
New-Item -ItemType Directory -Force -Path $buildRoot, $dist | Out-Null
Push-Location $repo
try {
    & $python -m PyInstaller --noconfirm --onedir --windowed --name NikkeAPS `
        --distpath $dist --workpath (Join-Path $buildRoot 'work') --specpath $buildRoot `
        --paths (Join-Path $repo 'src') `
        --icon (Join-Path $repo 'src/nikkeaps/resources/branding/nikkeaps.ico') `
        --add-data ((Join-Path $repo 'src/nikkeaps/resources') + ':nikkeaps/resources') `
        --collect-data rapidocr --collect-data qfluentwidgets --collect-data UnityPy.resources `
        --hidden-import UnityPy.resources --collect-data archspec --exclude-module pyfmodex desktop_app.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }

    $bundle = Join-Path $dist 'NikkeAPS'
    Copy-Item -LiteralPath '练度模板.xlsx', '启动设置示例.json', 'README.md', 'CONTRIBUTING.md' -Destination $bundle
    $bundleDocs = New-Item -ItemType Directory -Path (Join-Path $bundle 'docs') -Force
    Copy-Item -LiteralPath 'docs/首次使用说明.txt', 'docs/使用指南.md' -Destination $bundleDocs.FullName
    Copy-Item -LiteralPath 'docs/screenshots' -Destination $bundleDocs.FullName -Recurse -Force
    $readmeBrand = New-Item -ItemType Directory -Path (Join-Path $bundle 'src/nikkeaps/resources/branding') -Force
    Copy-Item -LiteralPath 'src/nikkeaps/resources/branding/nikkeaps.png' -Destination $readmeBrand.FullName
    $zip = Join-Path $dist 'NikkeAPS-Windows-x64.zip'
    Compress-Archive -Path $bundle -DestinationPath $zip -Force
    Get-FileHash -LiteralPath $zip -Algorithm SHA256
} finally {
    Pop-Location
}
