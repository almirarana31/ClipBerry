param([string]$Python = "python")
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonExe = (Get-Command $Python).Source
$oldPyInstallerCache = $env:PYINSTALLER_CONFIG_DIR
Push-Location $root
try {
    $distribution = Join-Path $root '.build\dist'
    $work = Join-Path $root '.build\pyinstaller'
    $release = Join-Path $root 'release'
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $work 'cache'
    New-Item -ItemType Directory -Force $distribution, $work, $release | Out-Null
    $icon = Join-Path $work 'ClipBerry.ico'
    & $pythonExe (Join-Path $PSScriptRoot 'icon.py') $icon
    if ($LASTEXITCODE) { throw "Could not create the app icon." }
    $pack = @('--noconfirm','--clean','--onedir','--windowed','--noupx','--name','ClipBerry',
              '--icon',$icon,
              '--distpath',$distribution,'--workpath',$work,'--specpath',$work,
              '--exclude-module','tkinter','--exclude-module','pytest',
              (Join-Path $root 'src\clipberry_entry.py'))
    & $pythonExe -m PyInstaller @pack
    if ($LASTEXITCODE) { throw "PyInstaller failed ($LASTEXITCODE)." }
    $bundle = Join-Path $distribution 'ClipBerry'
    $licenses = Join-Path $bundle 'Licenses'
    New-Item -ItemType Directory -Force $licenses | Out-Null
    & $pythonExe (Join-Path $PSScriptRoot 'licenses.py') $licenses
    if ($LASTEXITCODE) { throw "Could not gather distribution licenses." }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'QUICK_START.txt') -Destination $bundle
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'THIRD_PARTY.txt') -Destination $licenses
    Copy-Item (Join-Path $PSScriptRoot 'licenses\*.txt') -Destination $licenses
    $archive = Join-Path $release 'ClipBerry-v1.0.0-Windows.zip'
    $candidate = Join-Path $work 'candidate.zip'
    Compress-Archive -Path (Join-Path $bundle '*') -DestinationPath $candidate -CompressionLevel Optimal -Force
    & $pythonExe (Join-Path $PSScriptRoot 'verify_archive.py') $candidate
    if ($LASTEXITCODE) { throw "Release archive verification failed." }
    Move-Item -LiteralPath $candidate -Destination $archive -Force
    Get-FileHash -Algorithm SHA256 -LiteralPath $archive
} finally {
    $env:PYINSTALLER_CONFIG_DIR = $oldPyInstallerCache
    Pop-Location
}
