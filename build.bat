@echo off
rem Build the image locally (requires Docker Desktop).
rem Usage: build.bat -Save
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build.ps1" %*
