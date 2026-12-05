param([string]$OutputDirectory = 'outputs\portable')

$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'scripts/build-portable.ps1') -OutputDirectory $OutputDirectory
