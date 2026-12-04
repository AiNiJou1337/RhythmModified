param([string]$OutputDirectory = 'release')
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$releasePath = if ([System.IO.Path]::IsPathRooted($OutputDirectory)) { $OutputDirectory } else { Join-Path $projectRoot $OutputDirectory }
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$originalBuildPath = $env:PATH
$pythonBase = & $pythonPath -c "import sys; print(sys.base_prefix)"
try {
    # Avoid collecting DLLs from unrelated Conda/Poppler installations.
    $env:PATH = @((Split-Path $pythonPath), $pythonBase, (Join-Path $env:WINDIR 'System32'), $env:WINDIR) -join ';'
    Push-Location -LiteralPath (Join-Path $projectRoot 'RhythmAlign')
    try {
        # 注：去掉 --clean——它会触发 shutil.rmtree 清理 workpath，被 WorkBuddy 的
        # 回收站保护(safe-delete)拦截导致打包失败。打包前由外部手动清理 .runtime\build。
        & $pythonPath -m PyInstaller --noconfirm --distpath $releasePath --workpath (Join-Path $projectRoot '.runtime\build') 'RhythmAlign.spec'
        if ($LASTEXITCODE -ne 0) { throw '打包失败，请检查输出。' }
    } finally { Pop-Location }
} finally { $env:PATH = $originalBuildPath }
Copy-Item -LiteralPath (Join-Path $projectRoot 'docs\文件命名教程.md') -Destination (Join-Path $releasePath 'RhythmModified\文件命名教程.md')
Write-Output "完成：$releasePath/RhythmModified/RhythmModified.exe"
