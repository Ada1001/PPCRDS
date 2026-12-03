param([switch]$Check)

$ErrorActionPreference = 'Stop'

# MediaPipe on Windows needs an ASCII path to its bundled model files.
$subst = Join-Path $env:SystemRoot 'System32\subst.exe'
$projectRoot = $PSScriptRoot
$drive = $null
if ($projectRoot -cmatch '[^\x00-\x7F]') {
    foreach ($letter in 'Z', 'Y', 'X', 'W', 'V', 'U', 'T', 'S', 'R', 'Q', 'P') {
        $candidate = "${letter}:"
        if (Test-Path -LiteralPath "$candidate\") {
            continue
        }
        & $subst $candidate $PSScriptRoot *> $null
        if ($LASTEXITCODE -eq 0) {
            $drive = $candidate
            $projectRoot = "$drive\"
            break
        }
    }
    if (-not $drive) {
        throw 'Could not assign a temporary drive letter for MediaPipe.'
    }
}

$previousPythonPath = $env:PYTHONPATH
$previousPythonHome = $env:PYTHONHOME
$backendExitCode = 1
try {
    $bundledPython = Join-Path $projectRoot '.python-runtime\cpython-3.10.22-local\python.exe'
    $packages = Join-Path $projectRoot '.venv\Lib\site-packages'
    $python = Join-Path $projectRoot '.venv\Scripts\python.exe'
    if ((Test-Path -LiteralPath $bundledPython -PathType Leaf) -and (Test-Path -LiteralPath $packages -PathType Container)) {
        # The Windows venv launcher and pip wrappers retain paths from its original machine.
        $python = $bundledPython
        $env:PYTHONPATH = $packages
        $env:PYTHONHOME = $null
    } elseif (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        $python = (Get-Command python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
        if (-not $python) {
            throw 'Python was not found. Install Python 3.10 and run setup_env.py.'
        }
    }

    Push-Location -LiteralPath $projectRoot
    try {
        if ($Check) {
            & $python -B -c 'import flask, flask_socketio, flask_cors, cv2, mediapipe, pylsl, numpy, PIL, imutils; mesh = mediapipe.solutions.face_mesh.FaceMesh(); mesh.close(); print(''Python dependencies and MediaPipe model: OK'')'
        } else {
            & $python -B -u (Join-Path $projectRoot 'data\flask_server.py')
        }
        $backendExitCode = $LASTEXITCODE
    }
    finally {
        Pop-Location
    }
}
finally {
    $env:PYTHONPATH = $previousPythonPath
    $env:PYTHONHOME = $previousPythonHome
    if ($drive) {
        & $subst $drive /D
    }
}
exit $backendExitCode
