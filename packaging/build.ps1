param([string]$ReleaseLabel = '0.1.0', [string]$Python = 'python', [string]$BuildCommit, [Parameter(Mandatory=$true)][string]$PystraySource)
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$distRoot = Join-Path $project (Join-Path 'dist' "OpenFlashAir-$ReleaseLabel")
$workRoot = Join-Path $project (Join-Path 'work' "pyinstaller-$ReleaseLabel")
$specRoot = Join-Path $project (Join-Path 'work' "pyinstaller-spec-$ReleaseLabel")
if (-not $BuildCommit) { $BuildCommit = (& git -C $project rev-parse HEAD).Trim() }
if ($BuildCommit -notmatch '^[0-9a-f]{40}$') { throw 'Provide the exact source commit with -BuildCommit.' }
$metadataDir = Join-Path $project (Join-Path 'work' "metadata-$ReleaseLabel")
New-Item -ItemType Directory -Force -Path $metadataDir | Out-Null
$metadata = Join-Path $metadataDir 'build-metadata.json'
@{commit=$BuildCommit; built_utc=[DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')} |
  ConvertTo-Json -Compress | Set-Content -LiteralPath $metadata -Encoding UTF8
& $Python -m PyInstaller --noconfirm --clean --windowed --name OpenFlashAir `
  --exclude-module numpy `
  --exclude-module pystray `
  --hidden-import six.moves `
  --add-data ("{0};openflashair" -f $metadata) `
  --add-data ("{0};pystray" -f $PystraySource) `
  --icon (Join-Path $project 'openflashair\OpenFlashAir_icon_centered.ico') `
  --add-data ("{0};openflashair" -f (Join-Path $project 'openflashair\OpenFlashAir_icon_centered.ico')) `
  --add-data ("{0};openflashair\assets" -f (Join-Path $project 'openflashair\assets')) `
  --paths $project --distpath $distRoot --workpath $workRoot `
  --specpath $specRoot (Join-Path $project 'run_openflashair.py')

if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
