$ErrorActionPreference = "Stop"

$CoreRepo = "https://github.com/Ahsan6712/CORE.git"
$CoreHome = if ($env:CORE_HOME) { $env:CORE_HOME } else { Join-Path $env:USERPROFILE ".core" }
$CompilerDir = Join-Path $CoreHome "compiler"
$VenvDir = Join-Path $CoreHome ".venv"
$ScriptsDir = Join-Path $VenvDir "Scripts"

Write-Host "Installing CORE into $CoreHome ..."

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "python (3.12+) is required to install CORE."
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "git is required to install CORE."
}

New-Item -ItemType Directory -Force -Path $CoreHome | Out-Null

if (Test-Path (Join-Path $CompilerDir ".git")) {
    Write-Host "Updating existing CORE installation..."
    git -C $CompilerDir pull --ff-only origin main
} else {
    if (Test-Path $CompilerDir) { Remove-Item -Recurse -Force $CompilerDir }
    git clone --depth 1 $CoreRepo $CompilerDir
}

python -m venv $VenvDir
& (Join-Path $ScriptsDir "pip.exe") install --quiet --upgrade pip
& (Join-Path $ScriptsDir "pip.exe") install --quiet $CompilerDir

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $UserPath -or $UserPath -notlike "*$ScriptsDir*") {
    $NewPath = if ($UserPath) { "$ScriptsDir;$UserPath" } else { $ScriptsDir }
    [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
    Write-Host "Added $ScriptsDir to your User PATH. Restart your terminal to use 'corec'."
}

Write-Host ""
Write-Host "CORE installed successfully!"
Write-Host "Try it out:"
Write-Host "  corec run `"$CompilerDir\examples\production_showcase.core`""
