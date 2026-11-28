@echo off
title Publish Lairiat to GitHub
cd /d "%~dp0"
where git >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo Git is not installed. Follow docs\GITHUB_PUBLISH_GUIDE.md to upload via your browser (no code required).
    pause
    exit /b 1
)
set /p REPO_URL=Paste your empty GitHub repo URL (e.g. https://github.com/yourname/Lairiat.git): 
git init
git add .
git commit -m "Initial release: Lairiat v1.0"
git branch -M main
git remote add origin %REPO_URL%
git push -u origin main
echo.
echo Done! Your Lairiat repository is live on GitHub.
pause
