@echo off
echo Starting NamBot...
echo Start Lavalink first with run_lavalink.bat (in a separate window).
echo MUSIC_BACKEND defaults to auto: native first, Lavalink fallback.
pip install -r requirements.txt
python main.py
pause
