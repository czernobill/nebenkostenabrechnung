@echo off
setlocal
cd /d "%~dp0"
title Nebenkostenabrechnung

set "CONDA_BAT="
for /f "delims=" %%i in ('where conda.bat 2^>nul') do if not defined CONDA_BAT set "CONDA_BAT=%%i"
for %%d in ("%USERPROFILE%\miniconda3" "%USERPROFILE%\anaconda3" "%USERPROFILE%\miniforge3" "%LOCALAPPDATA%\miniconda3" "%LOCALAPPDATA%\miniforge3" "%ProgramData%\miniconda3" "%ProgramData%\anaconda3" "%ProgramData%\miniforge3") do (
  if not defined CONDA_BAT if exist "%%~d\condabin\conda.bat" set "CONDA_BAT=%%~d\condabin\conda.bat"
)
if not defined CONDA_BAT (
  echo conda wurde nicht gefunden.
  echo Bitte in der Anaconda-Eingabeaufforderung in diesen Ordner wechseln und start.bat dort aufrufen.
  pause
  exit /b 1
)

call "%CONDA_BAT%" activate nebenkosten >nul 2>nul
if errorlevel 1 (
  echo Erster Start: Die Umgebung "nebenkosten" wird eingerichtet. Das dauert einige Minuten.
  call "%CONDA_BAT%" env create -f environment.yml
  if errorlevel 1 goto fehler
  call "%CONDA_BAT%" activate nebenkosten
  if errorlevel 1 goto fehler
)

python -c "import pypdf" >nul 2>nul
if errorlevel 1 (
  echo Neue Bestandteile werden installiert. Das dauert einen Moment.
  call "%CONDA_BAT%" env update -n nebenkosten -f environment.yml
  if errorlevel 1 goto fehler
)

echo Die Oberflaeche oeffnet sich im Browser: http://127.0.0.1:8765
echo Dieses Fenster offen lassen. Zum Beenden schliessen.
python main.py
if errorlevel 1 goto fehler
exit /b 0

:fehler
echo.
echo Es ist ein Fehler aufgetreten. Die Meldung steht oben.
pause
exit /b 1
