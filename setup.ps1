$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) { python -m venv .venv }
& '.\.venv\Scripts\python.exe' -m pip install -r 'RhythmAlign/requirements-lock.txt'
if ($LASTEXITCODE -ne 0) { throw '依赖安装失败，请检查网络后重试。' }
