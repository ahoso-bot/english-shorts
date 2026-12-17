---
name: english-shorts-factory
description: >-
  Zero-waste mass-production workflow for Monochrome Magazine English Learning YouTube Shorts.
  Activate whenever the user wants to create one or many English learning Shorts videos,
  read problems from the Google Sheets ledger, add sentences to the batch queue, generate
  YouTube titles/descriptions/thumbnails, or run scheduled YouTube uploads.
---

# English Shorts Mass-Production Factory (Zero-Waste Workflow)

> **Default Channel Strategy (Long-Form First -> Auto-Extract Shorts)**:
> When creating new content from scratch, prefer authoring a 16:9 long-form blueprint in `input/longform/<topic>.json` (see `english-longform-factory` skill) and extracting Shorts via `scripts/extract_shorts_from_longform.py` or `scripts/produce_longform.py --merge-shorts-queue --produce-shorts`. Extracted Shorts automatically include `source_longform_title` so their YouTube descriptions drive viewers to the full video.
> **Mandatory Long-Sentence Rule**: Whenever the input English sentence is long or structurally dense (e.g., ~25+ words, multi-clause literary/exam translation with vocabulary notes), **ALWAYS** produce a 16:9 long-form video (`english-longform-factory`) instead of a standalone 9:16 Short.
> Direct Shorts-only authoring in `input/queue.json` remains supported only for concise standalone Google Sheets problems.

## Core Principle: Separate Reasoning from Deterministic Production

Never spend LLM tokens generating video timings, animations, hook variations, thumbnails, FFmpeg commands, or YouTube boilerplate.
Only **linguistic analysis of new English sentences** requires reasoning — everything else is handled deterministically by Python at **0 token cost**.

| Layer | Responsibility | Cost |
| :--- | :--- | :--- |
| **0. Problem Ledger (Google Sheets)** | Spreadsheet ID: `1Xo9OFFjqh47LeB0QJKdg3VCBax4fu5cVOixjoKrBWbU` (Tab: `問題リスト`). Read rows where Column A (`ステータス`) == `未作成` via `gsheets readonly read`. | **0 tokens** |
| **1. Blueprint Authoring (LLM)** | Convert `未作成` problems into compact 15-line Content Blueprint JSON objects in `input/queue.json` (batch 10–30 sentences in one turn). | Minimal (~200 tokens / video) |
| **2. Hook Hydration (`src/hook_templates.py`)** | Select reusable hook template by `(level, question_format)` from `config/hook_templates.json`. | **0 tokens** |
| **3. Script Compiler (`src/script_compiler.py`)** | Expand blueprint into full 7-beat Monochrome Magazine script (5s countdown, frosted-glass unblur, static camera, SFX, Like/Save CTA). | **0 tokens** |
| **4. Metadata, Title Engine & Thumbnail (`src/title_engine.py`, `src/metadata_generator.py`, `src/visuals/thumbnail_generator.py`)** | Generate spoiler-free A/B-tagged YouTube Shorts Title from `config/title_templates.json`, Description (with VOICEVOX credit & study notes), Pinned Comment draft, Hashtags (`output/metadata/meta_*.txt`) and 1080×1920 cover thumbnail (`output/thumbnails/thumb_*.png`). | **0 tokens** |
| **5. Batch Renderer (`scripts/batch_produce.py`)** | Keep local VOICEVOX (`青山龍星` speaker 13) warm, synthesize English audio (`en-US-GuyNeural`), render 30fps MP4, validate with FFprobe, skip already-rendered hashes via `output/manifest.json`, export `output/batch_summary.csv`. | **0 tokens** |
| **6. Scheduled YouTube Upload (`scripts/youtube_upload.py`)** | Upload unuploaded videos from `output/batch_summary.csv` with JST `publishAt` schedule and update `output/uploaded_manifest.json` (with A/B attribution tags). | **0 tokens** |
| **7. Growth Audit & Analytics (`scripts/ecosystem_audit.py`, `scripts/refresh_metadata.py`, `scripts/youtube_analytics.py`)** | Audit runway/content mix/title duplicates, refresh metadata without re-rendering MP4s, and track YouTube performance by level, format, hook, and title angle. | **0 tokens** |

## Allowed Blueprint Enums

- **`level`**:
  - `"standard"` — 共通テスト・MARCHレベル
  - `"high"` — 早慶・旧帝大レベル
  - `"expert"` — 東大・京大レベル
  - `"practical"` — TOEIC900・ネイティブレベル
- **`question_format`**:
  - `"translation"` — 英文和訳
  - `"idiom_trap"` — 熟語・誤訳トラップ
  - `"syntax_complex"` — 難関構文・挿入/省略/倒置/too...to
  - `"grammar_nuance"` — 語法・語順・ニュアンス
  - `"fill_in_blank"` — 4択・空所補充クイズ（`choices` 配列対応）
- **`reveal_effect`** (explanation reveal — **frosted glass only, never use sticky_note**):
  - `"frosted_glass"` — すりガラスのぼかしが解けて鮮明化
  - `"none"` — 通常表示
- **`camera_motion`**: `"zoom_in"` / `"zoom_out"` (isolated to the **center text layer only** — outer paper frame, top HUD, sentence box, stamp, CTA, and bottom caption stay completely static) or `"static"`.
- **Per-Track BGM Volume Multipliers**: Configured in `config/settings.json` (`audio.bgm_track_volume_multipliers`) and applied automatically by `get_bgm_volume()` across both Shorts and Long-Form (e.g., drum-and-bass track `musinova-glass-buildings-liquid-jungle-breakbeat-drum-and-bass-loopable-edit-358429.mp3` is attenuated to `0.80` / -20%).
- **Hashtag rule**: Always use lowercase **`#shorts`** (never `#Shorts`) in titles and descriptions.
- **Complete Sentence Rule (Mandatory)**: Every Short's `sentence` MUST be a **grammatically complete standalone English sentence** (capitalized start, complete main clause, proper end punctuation). Never generate a Short from a half-sentence clause fragment (e.g., ending with a comma or starting mid-sentence in lowercase).

## Standard Operating Procedure

1. **Read Pending Problems from Google Sheets** (if requested):
   ```powershell
   gsheets readonly read 1Xo9OFFjqh47LeB0QJKdg3VCBax4fu5cVOixjoKrBWbU '問題リスト!A1:I100'
   ```
   Collect all rows where `ステータス == 未作成`.
2. **Append Compact Blueprints** to `input/queue.json` (keep each explanation `narration` concise ~30–45 Japanese chars so total video length stays ~32–42s).
3. **Run Zero-LLM Batch Factory**:
   ```powershell
   C:\Users\user\AppData\Local\Python\bin\python.exe scripts/batch_produce.py --queue input/queue.json
   ```
4. **Update Google Sheets Status**:
   Write `生成済み` to Column A, YouTube Title to Column G, and MP4 filename to Column H for completed rows using narrow `gsheets mutate write` ranges.
5. **Optional Scheduled YouTube Upload**:
   ```powershell
   # Preview schedule
   C:\Users\user\AppData\Local\Python\bin\python.exe scripts/youtube_upload.py --dry-run --start-date YYYY-MM-DD --time 19:00
   # Execute upload (requires config/youtube_client_secret.json — see YOUTUBE_SETUP.md)
   C:\Users\user\AppData\Local\Python\bin\python.exe scripts/youtube_upload.py --start-date YYYY-MM-DD --time 19:00 --interval-hours 24
   ```
6. **Optional Scheduled TikTok Upload (via Zernio)**:
   ```powershell
   # Check connected TikTok account
   C:\Users\user\AppData\Local\Python\bin\python.exe scripts/tiktok_upload.py --check-account
   # Preview schedule
   C:\Users\user\AppData\Local\Python\bin\python.exe scripts/tiktok_upload.py --dry-run --start-date YYYY-MM-DD --time 19:00
   # Execute scheduled upload (requires ZERNIO_API_KEY in .env)
   C:\Users\user\AppData\Local\Python\bin\python.exe scripts/tiktok_upload.py --start-date YYYY-MM-DD --time 19:00 --interval-hours 24
   ```
