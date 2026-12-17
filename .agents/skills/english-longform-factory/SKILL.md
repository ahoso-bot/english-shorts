---
name: english-longform-factory
description: >-
  Zero-waste production workflow for 16:9 (1920x1080) Monochrome Magazine English Learning
  long-form YouTube videos AND automatic extraction of 9:16 Shorts from each long-form video
  (Long-Form First -> Auto-Extract Shorts). Activate whenever the user wants to create a
  horizontal / regular-length video, derive Shorts from a long-form video, generate 1280x720
  thumbnails and YouTube chapters, or schedule-upload long-form videos to YouTube.
---

# English Long-Form First Factory (16:9 Long-Form -> Auto-Extract 9:16 Shorts)

## Core Principle: Long-Form First, Shorts Derived Deterministically (0 Extra LLM Tokens)

> **Mandatory Long-Sentence Rule**: Whenever the user provides a long or structurally dense English sentence (e.g., ~25+ words, multi-clause literary/exam translation with vocabulary notes) and asks to create a video, **ALWAYS** create a 16:9 long-form video (`input/longform/<topic>.json` + `scripts/produce_longform.py`) rather than a standalone 9:16 Short.

Author **one** long-form blueprint JSON under `input/longform/<topic>.json` (`lecture` or `compilation` mode).
Running `scripts/produce_longform.py` renders the 16:9 long-form video **and automatically extracts 9:16 Shorts blueprints** (`output/longform/extracted_shorts_queue.json`) with `source_longform_title` attached so every derived Short automatically links viewers back to the full video in its YouTube description.

## Standard Operating Procedure (Long-Form -> Shorts)

### 1. Author Long-Form Blueprint (`input/longform/<topic>.json`)
Supports two modes:
- **`lecture` mode**: `sections[*].slides[*]` (`concept`, `comparison`, `example`, `question`, `countdown`, `answer`) + `summary_items`.
  - **0:00 Immediate Problem Rule (Mandatory Default)**: Present **問①** (`question` slide) directly from `0:00` (the very first frame) without any `title_cover` or Chapter 1 divider card delay. When Chapter 1 starts with a `question` slide, `compile_lecture_blueprint` automatically skips `title_cover` and Chapter 1's `chapter_card` (if a brief `intro_narration` hook is provided, it is spoken over the `0:00` 問① screen right before the English audio).
  - **Question Numbering Convention (Mandatory)**: Never use raw workbook IDs like `Q004`, `Q.004`, `Q01`, or `QUESTION 01` in visible text, chapter titles, badges, or narration. Always use circled-number labels: **`問①`**, **`問②`**, **`問③`**, ... (`format_question_label`).
  - **Per-Chapter Non-Overlapping BGM Switching**: `LongformProductionPipeline` switches BGM tracks per chapter using exact `time_sec` chapter boundaries with smooth fade-in/fade-out and strict non-overlap clamping (unless a single `bgm_file` override is set).
  - Every `example` / `question` slide (unless `"skip_shorts": true`) and any explicit `"shorts_clips": [...]` is automatically extracted into a 9:16 Shorts blueprint.
  - **Complete Sentence Rule for Derived Shorts (Mandatory)**: Every derived 9:16 Short MUST present a **grammatically complete standalone English sentence** (capitalized start, complete main clause, proper end punctuation `.` / `?` / `!`). **NEVER** extract half-sentence fragments (e.g., an `If ... ,` subordinate clause without a main clause, or a second half starting with lowercase `no doubt ...` / `but ...`). When a long-form `example` slide only shows a partial clause for dissection, set `"skip_shorts": true` on that slide and instead author complete, standalone Shorts sentences in `"shorts_clips": [...]` (using the key grammar/vocabulary pattern in a crisp complete sentence).
- **`compilation` mode**: `problems` array of Shorts-compatible blueprints.
  - Also opens directly at `0:00` on **`問①`** (`question` slide) and labels all problems **`問①`**, **`問②`**, **`問③`**, ... by default.
  - Every problem in `problems` is automatically extracted into a 9:16 Shorts blueprint.

Templates: `input/longform/sample_lecture.json` and `input/longform/sample_compilation.json`.

### 2. Produce 16:9 Long-Form Video + Auto-Extract (and Optionally Render) 9:16 Shorts

```powershell
# Render 16:9 long-form video + auto-extract Shorts blueprints + merge into input/queue.json + render all Shorts
C:\Users\user\AppData\Local\Python\bin\python.exe scripts/produce_longform.py `
  --input input/longform/<topic>.json `
  --merge-shorts-queue `
  --produce-shorts
```

Or extract & render Shorts separately from any existing long-form blueprint:
```powershell
C:\Users\user\AppData\Local\Python\bin\python.exe scripts/extract_shorts_from_longform.py `
  --input input/longform/<topic>.json `
  --merge-queue `
  --produce
```

## Outputs

- **Long-form (16:9)** under `output/longform/`:
  - `videos/longform_*.mp4` (1920×1080, 30fps, H.264, AAC 192k, faststart)
  - `thumbnails/thumb_*.png` (1280×720 cover thumbnail)
  - `metadata/meta_*.txt` & `.json` (Title, Pinned Comment, Description with auto-computed `00:00` YouTube Chapters)
  - `extracted_shorts_queue.json` (derived 9:16 Shorts blueprints)
  - `batch_summary.csv` & `manifest.json`
- **Derived Shorts (9:16)** under `output/` (via `scripts/batch_produce.py`):
  - Standard 1080×1920 Shorts MP4s, thumbnails, and metadata including `📺 本編の完全解説（通常動画）` promo line.

## Scheduled YouTube Upload

```powershell
# 1. Long-form video (default weekly = 168h, reuses config/youtube_token.json)
C:\Users\user\AppData\Local\Python\bin\python.exe scripts/youtube_upload_longform.py --dry-run --start-date YYYY-MM-DD --time 18:00
C:\Users\user\AppData\Local\Python\bin\python.exe scripts/youtube_upload_longform.py --start-date YYYY-MM-DD --time 18:00 --interval-hours 168

# 2. Derived Shorts (daily = 24h)
C:\Users\user\AppData\Local\Python\bin\python.exe scripts/youtube_upload.py --dry-run --start-date YYYY-MM-DD --time 19:00
```
