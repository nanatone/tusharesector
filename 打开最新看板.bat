@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion

pushd "%~dp0" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] 无法切换到脚本所在目录: %~dp0
  pause
  exit /b 1
)

set "PY_EXE="
set "PY_PRE="

if exist "python-embed\python.exe" (
  set "PY_EXE=python-embed\python.exe"
)

if not defined PY_EXE (
  where py >nul 2>&1
  if not errorlevel 1 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 (
      set "PY_EXE=py"
      set "PY_PRE=-3"
    )
  )
)

if not defined PY_EXE (
  where python >nul 2>&1
  if not errorlevel 1 (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if not errorlevel 1 (
      set "PY_EXE=python"
    )
  )
)

if not defined PY_EXE (
  for %%P in (
    "D:\anaconda3\python.exe"
    "C:\anaconda3\python.exe"
    "%USERPROFILE%\anaconda3\python.exe"
    "%USERPROFILE%\miniconda3\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
  ) do (
    if not defined PY_EXE if exist %%~P (
      "%%~P" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
      if not errorlevel 1 set "PY_EXE=%%~P"
    )
  )
)

if not defined PY_EXE (
  echo 未检测到 Python 3.10+，将直接用浏览器打开当前随附快照（联网时会自动核对线上最新版）...
  if exist "site\index.html" start "" "site\index.html"
  echo 如需在本机直连 Tushare 实时更新，请安装 Python 3.10+ 或在目录中放入 python-embed。
  pause
  popd
  exit /b 0
)

set "NO_PAUSE="
set "PY_ARGS="
for %%A in (%*) do (
  if /I "%%~A"=="--no-pause" (
    set "NO_PAUSE=1"
  ) else (
    set "PY_ARGS=!PY_ARGS! "%%~A""
  )
)

if defined PY_PRE (
  "%PY_EXE%" %PY_PRE% -u scripts\open_latest.py !PY_ARGS!
) else (
  "%PY_EXE%" -u scripts\open_latest.py !PY_ARGS!
)
set "RC=!ERRORLEVEL!"

if not defined NO_PAUSE (
  if not "!RC!"=="0" (
    echo.
    echo 如需排查上方提示，请查看输出信息后按任意键关闭窗口。
    pause
  ) else (
    timeout /t 3 /nobreak >nul 2>&1
  )
)

popd
exit /b !RC!
