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
        --collect-data rapidocr --collect-data qfluentwidgets desktop_app.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }

    $bundle = Join-Path $dist 'NikkeAPS'
    Copy-Item -LiteralPath '练度模板.xlsx', '启动设置示例.json', 'README.md', 'CONTRIBUTING.md' -Destination $bundle
    $bundleDocs = New-Item -ItemType Directory -Path (Join-Path $bundle 'docs') -Force
    Copy-Item -LiteralPath 'docs/首次使用说明.txt', 'docs/使用指南.md' -Destination $bundleDocs.FullName
    Copy-Item -LiteralPath 'docs/screenshots' -Destination $bundleDocs.FullName -Recurse -Force
    $readmeBrand = New-Item -ItemType Directory -Path (Join-Path $bundle 'src/nikkeaps/resources/branding') -Force
    Copy-Item -LiteralPath 'src/nikkeaps/resources/branding/nikkeaps.png' -Destination $readmeBrand.FullName
    $equipment = Get-ChildItem -Path 'outputs/game_assets/*/07_装备图标/装备图标_72张.zip' -File |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($equipment) { Copy-Item -LiteralPath $equipment.FullName -Destination $bundle }
    $portraitAssets = Get-ChildItem -Path 'outputs/game_assets/*/05_通用图标/atlas_character_detail_res' -Directory |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($portraitAssets) {
        $relative = Join-Path $portraitAssets.Parent.Parent.Name '05_通用图标/atlas_character_detail_res'
        $portraitLibrary = New-Item -ItemType Directory -Path (Join-Path (Join-Path $bundle 'outputs/game_assets') $relative) -Force
        foreach ($name in @('icn_stand.png', 'icn_battle.png', 'icn_viewmode.png')) {
            $icon = Join-Path $portraitAssets.FullName $name
            if (Test-Path -LiteralPath $icon -PathType Leaf) {
                Copy-Item -LiteralPath $icon -Destination $portraitLibrary.FullName
            }
        }
    }
    $skills = Get-ChildItem -Path 'outputs/game_assets/*/01_收藏品与角色技能图标/技能1与技能2对应表.json' -File |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($skills) {
        $relative = Join-Path $skills.Directory.Parent.Name $skills.Directory.Name
        $skillLibrary = New-Item -ItemType Directory -Path (Join-Path (Join-Path $bundle 'outputs/game_assets') $relative) -Force
        Copy-Item -LiteralPath $skills.FullName -Destination $skillLibrary.FullName
        foreach ($folder in @('01_收藏品玩偶', '05_角色技能图标', '08_按角色_技能1与技能2')) {
            $iconFolder = Join-Path $skills.Directory.FullName $folder
            if (Test-Path -LiteralPath $iconFolder) {
                Copy-Item -LiteralPath $iconFolder -Destination $skillLibrary.FullName -Recurse
            }
        }
        $treasureIcons = Join-Path $skills.Directory.FullName '02_角色珍藏品/小图标'
        if (Test-Path -LiteralPath $treasureIcons -PathType Container) {
            $treasureLibrary = New-Item -ItemType Directory -Path (Join-Path $skillLibrary.FullName '02_角色珍藏品') -Force
            Copy-Item -LiteralPath $treasureIcons -Destination $treasureLibrary.FullName -Recurse
        }
    }
    & $python -c 'import sys; from pathlib import Path; from nikkeaps.extraction.roster_portraits import RosterPortraits, PACKED_LIBRARY; RosterPortraits(Path.cwd()).write_library(Path(sys.argv[1]) / PACKED_LIBRARY)' $bundle
    if ($LASTEXITCODE -ne 0) { throw 'Roster portrait library export failed.' }
    & $python -c 'import sys; from pathlib import Path; from nikkeaps.media.gallery_portraits import pack_gallery_portraits; pack_gallery_portraits(Path.cwd(), Path(sys.argv[1]))' $bundle
    if ($LASTEXITCODE -ne 0) { throw 'Gallery portrait library export failed.' }
    $traits = Get-ChildItem -Path 'outputs/game_assets/*/角色图鉴职业核验.json' -File |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($traits) { Copy-Item -LiteralPath $traits.FullName -Destination $bundle }
    $zip = Join-Path $dist 'NikkeAPS-Windows-x64.zip'
    Compress-Archive -Path $bundle -DestinationPath $zip -Force
    Get-FileHash -LiteralPath $zip -Algorithm SHA256
} finally {
    Pop-Location
}
