@echo off
cd /d "%~dp0"
python -m venv venv || goto :error
call venv\Scripts\activate.bat
python -m pip install --upgrade pip || goto :error
pip install -r requirements.txt || goto :error
python download_model.py || goto :error
echo.
echo Setup complete. Now run run.bat
pause
exit /b 0
:error
echo.
echo Setup failed. See the Troubleshooting section in README.md
pause
exit /b 1
