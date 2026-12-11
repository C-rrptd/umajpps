@echo off
rem Full JP server (UmaPS, AGPL-3.0). Separate save data; Archipelago only applies to its Global mode.
rem Plugin: put hachimi_redirect.dll in the game, set redirect to https://127.0.0.1:8444
cd /d "%~dp0"
if not exist umaps git clone --depth 1 https://github.com/maplehugs/umamusume_apworld umaps || (pause & exit /b 1)
call umaps\server\start-jp.bat %*
