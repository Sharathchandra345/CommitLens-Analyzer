param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    & $Python -m venv .venv
    if ($LASTEXITCODE) { throw 'Python 3.11+ is required. Specify its path with -Python.' }
    & ./.venv/Scripts/python.exe -m pip install '.[test]'
    if ($LASTEXITCODE) { throw 'Installation failed.' }
    & ./.venv/Scripts/commitlens.exe demo
    if ($LASTEXITCODE) { throw 'The offline demo failed.' }
} finally {
    Pop-Location
}
