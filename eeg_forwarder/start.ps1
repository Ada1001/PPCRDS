$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $root '.python-runtime\cpython-3.10.22-local\python.exe'
$packages = Join-Path $root '.venv\Lib\site-packages'
$python = Join-Path $root '.venv\Scripts\python.exe'
$previousPythonPath = $env:PYTHONPATH
$previousPythonHome = $env:PYTHONHOME
$exitCode = 1

try {
    if ((Test-Path -LiteralPath $runtime -PathType Leaf) -and (Test-Path -LiteralPath $packages -PathType Container)) {
        $python = $runtime
        $env:PYTHONPATH = $packages
        $env:PYTHONHOME = $null
    } elseif (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'Set up the PPCRDS Python environment before starting the EEG forwarder.'
    }
    & $python -B -u (Join-Path $PSScriptRoot 'forward.py') @args
    $exitCode = $LASTEXITCODE
} finally {
    $env:PYTHONPATH = $previousPythonPath
    $env:PYTHONHOME = $previousPythonHome
}
exit $exitCode
