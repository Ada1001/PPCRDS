@echo off
setlocal
if /i "%~1"=="--diting8" set "PPCRDS_EEG_DEVICE=diting8"

set "NODE_RUNTIME=%~dp0.node-runtime"
if not exist "%NODE_RUNTIME%\node.exe" goto missing_node
if not exist "%NODE_RUNTIME%\npm.cmd" goto missing_node
set "PATH=%NODE_RUNTIME%;%PATH%"

pushd "%~dp0" || exit /b 1
if not exist "node_modules\electron\dist\electron.exe" (
  echo [ERROR] Electron is missing. Copy the project's node_modules or install dependencies with .node-runtime\npm.cmd install.
  popd
  pause
  exit /b 1
)

call "%NODE_RUNTIME%\npm.cmd" run dev
set "APP_EXIT_CODE=%errorlevel%"
popd
if not "%APP_EXIT_CODE%"=="0" pause
exit /b %APP_EXIT_CODE%

:missing_node
echo [ERROR] Project Node.js is missing. Copy the .node-runtime directory with this project.
pause
exit /b 1
