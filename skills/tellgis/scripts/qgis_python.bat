@echo off
rem Runs a Python script with a Python that can import QGIS (PyQGIS) on Windows, with no window.
rem   qgis_python.bat --info               QGIS, GDAL and Python versions
rem   qgis_python.bat script.py [args...]  runs the script
rem Lookup order:
rem   1. QGIS_PYTHON_BAT=C:\path\to\python-qgis.bat   an explicit launcher
rem   2. QGIS in Program Files (the newest one)
rem   3. OSGeo4W
rem On macOS and Linux, use qgis_python.sh.
setlocal
set "BAT="
if defined QGIS_PYTHON_BAT goto given
for /d %%D in ("%ProgramFiles%\QGIS*") do call :look "%%~D\bin"
if not defined BAT if defined OSGEO4W_ROOT call :look "%OSGEO4W_ROOT%\bin"
if not defined BAT call :look "C:\OSGeo4W\bin"
if not defined BAT call :look "%LOCALAPPDATA%\Programs\OSGeo4W\bin"
if defined BAT goto found
echo QGIS not found in Program Files or OSGeo4W. Install it, or set QGIS_PYTHON_BAT to the full path of python-qgis.bat. 1>&2
exit /b 1

:given
set "BAT=%QGIS_PYTHON_BAT%"
if exist "%BAT%" goto found
echo QGIS_PYTHON_BAT points to a file that does not exist: "%BAT%" 1>&2
exit /b 1

:found
if "%~1"=="" goto usage
if not defined QT_QPA_PLATFORM set "QT_QPA_PLATFORM=offscreen"
if "%~1"=="--info" goto info
call "%BAT%" %*
exit /b %ERRORLEVEL%

:info
call "%BAT%" -c "import sys; from qgis.core import Qgis; from osgeo import gdal; print('QGIS', Qgis.version()); print('GDAL', gdal.__version__); print('Python', sys.version.split()[0]); print('QGIS Python:', sys.executable)"
exit /b %ERRORLEVEL%

:usage
echo Usage: qgis_python.bat script.py [args...] or --info 1>&2
exit /b 1

:look
if exist "%~1\python-qgis.bat" set "BAT=%~1\python-qgis.bat"
if exist "%~1\python-qgis-ltr.bat" set "BAT=%~1\python-qgis-ltr.bat"
exit /b 0
