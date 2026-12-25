@echo off
cd /d "C:\BSongs"
for /f "delims=" %%I in ('py -3.13 -c "import sys; print(sys.executable)" 2^>nul') do set "PY_EXE=%%I"
if not defined PY_EXE exit /b 1
set "PYW_EXE=%PY_EXE:python.exe=pythonw.exe%"
if exist "%PYW_EXE%" (
start "" "%PYW_EXE%" "C:\BSongs\batch.py"
) else (
start "" "%PY_EXE%" "C:\BSongs\batch.py"
)
