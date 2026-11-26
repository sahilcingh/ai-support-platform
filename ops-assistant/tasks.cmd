@echo off
rem Lets "tasks up", "tasks ask ..." etc. work from Command Prompt as well as PowerShell.
rem It just runs tasks.ps1 with PowerShell, passing every argument through.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tasks.ps1" %*
