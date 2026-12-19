@echo off
rem Deploy sources to the server and rebuild the container.
rem Usage: deploy.bat deploy@203.0.113.10
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy.ps1" %*
