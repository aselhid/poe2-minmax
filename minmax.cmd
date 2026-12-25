@echo off
setlocal
set PYTHONUTF8=1
where py >nul 2>nul
if errorlevel 1 (python "%~dp0tool\minmax.py" %*) else (py -3 "%~dp0tool\minmax.py" %*)
