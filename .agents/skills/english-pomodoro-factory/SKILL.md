---
name: english-pomodoro-factory
description: Production and cloud automation workflow for 16:9 English Study Pomodoro BGM long-form YouTube videos (1-2h watch-hour builder with Teppeki x Target 1,324-word active-recall mini-cards, break English quotes, 3-word flash review, phase-switching binaural beats, v3 high-CTR thumbnails, and $0/month GitHub Actions + Cloudflare R2/Workers Cron automation). Activate whenever the user asks to produce, edit, upload, or automate Pomodoro BGM study videos.
---

# English Study Pomodoro BGM Factory

Always read `docs/POMODORO_HANDOFF.md` first when resuming work in a new conversation to see the latest status, produced episodes, and pending upload queue.

## Key Architecture & Non-Negotiable Rules
1. **Never use energetic Shorts BGM (`assets/bgm/`)**: Pomodoro audio strictly uses calm music in `assets/pomodoro_bgm/focus/` (multi-track 3s crossfade + `loudnorm=I=-18`) and `assets/pomodoro_bgm/break/`, plus optional whisper-soft nature ambience from `assets/pomodoro_ambient/`.
2. **No chime bells**: Use `assets/sfx/countdown_321.mp3` at `seg.end_sec - 3.0` (volume `0.72`) with automatic BGM ducking to `28%` during countdown windows.
3. **Binaural beats (enabled by default, `--no-binaural` to disable)**: Inline zero-IO FFmpeg `aevalsrc` switching Focus=10Hz Alpha (`200/210Hz`) and Break=6Hz Theta (`180/186Hz`). Never use the trademarked term "Hemi-Sync" in public YouTube metadata; write "バイノーラルビート（α波10Hz / θ波6Hz）".
4. **3 Distinct Phase Designs & Animations**:
   - **Intro**: Minimalist centered `GET READY` + tabular countdown + 1-line summary (0.8s opening fade-in).
   - **Focus**: 2-column desk with 2x AA circular timer + rock-solid tabular digits + 3-second Active Recall vocab mini-card (`input/pomodoro/vocab_bank.json`, 1,324 words).
   - **Break**: Open photo-forward English quote column (`input/pomodoro/quotes_bank.json`, 30 curated quotes) + last 18s 3-word `QUICK REVIEW` flash quiz.
   - **Transitions**: Full-screen `FOCUS TIME` / `BREAK TIME` bumper with expanding accent rule + OpenCV SIMD `fast_blend_rgb`.
5. **High-Speed Rendering**: OpenCV YUV420P direct pipe (`8fps` default), transition-safe parallel chunking (`ProcessPoolExecutor`), lossless `-c:v copy` concat, `mutagen` duration probing.
6. **YouTube Upload Safety**: Never upload `demo_2min` rows from `output/pomodoro/batch_summary.csv`. Always filter production videos into `output/pomodoro/publish_queue.csv` before running `scripts/youtube_upload_longform.py`.
7. **Git Safety**: Keep `config/youtube_*.json` and `assets/pomodoro_*` gitignored (media syncs via `scripts/r2_sync.py` to Cloudflare R2). Confirm `git remote -v` points to the dedicated `english-shorts` repo before pushing.

## Standard Commands
```powershell
# Run full unit & flicker-regression test suite
python -m pytest tests/test_pomodoro.py -v

# Fast 2.5-min demo verification
python scripts/produce_pomodoro.py --preset demo_2min --episode 1 --workers 2 --output-fps 8 --force

# Production 1h / 2h episodes
python scripts/produce_pomodoro.py --preset morning_1h_25x2 --episode 2 --vocab-start 51
python scripts/produce_pomodoro.py --preset midnight_2h_25x4 --episode 3 --vocab-start 101

# Scheduled YouTube upload (production-only queue)
python scripts/youtube_upload_longform.py --csv output/pomodoro/publish_queue.csv --start-date YYYY-MM-DD --time 18:00 --limit 1

# Cloudflare R2 asset & state sync
python scripts/r2_sync.py push-assets
python scripts/r2_sync.py get-state
```
