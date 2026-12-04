$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw '请先运行 setup.ps1 安装依赖。' }
Start-Process -FilePath $pythonPath -ArgumentList @('ui_main.py') -WorkingDirectory (Join-Path $projectRoot 'RhythmAlign') -WindowStyle Hidden
