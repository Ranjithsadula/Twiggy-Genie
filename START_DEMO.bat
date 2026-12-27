@echo off
setlocal
cd /d "%~dp0"
set "STORAGE=sql"
set "DATABASE_URL=sqlite:///twiggy-demo.db"
echo SQLite demo only. Data stays separate from MongoDB.
call START.bat
