@echo off
REM Runs a DropCoach script with the project's Python, e.g.
REM   run app.py --camera 1 --serial COM3
REM   run tune_color.py --camera 1
REM   run list_cameras.py
"%~dp0.venv\Scripts\python" %*
