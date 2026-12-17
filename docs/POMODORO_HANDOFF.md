# 英語学習ポモドーロBGM動画ファクトリー 引き継ぎドキュメント

> **新しいチャットでの始め方**：
> 新しいチャットで `@docs/POMODORO_HANDOFF.md` を参照するか、「ポモドーロ動画の続きを進めたい」と伝えるだけで、専用スキル（`.agents/skills/english-pomodoro-factory/SKILL.md`）とあわせて即座に文脈を引き継げます。

---

## 1. 現在の完成状況（2026-12-17 時点）

### 実装・検証済みシステム
- **コアエンジン (`src/pomodoro/`)**
  - `themes.py`：3テーマ（`editorial_light` / `midnight_dark` / `sepia_press`）＋3場面別背景写真の自動割当（`resolve_phase_backgrounds`）
  - `planner.py`：Intro（準備カウントダウン）＋Focus（60秒ごと単語ミニカード）＋Break（英語名言＋ラスト18秒の直前セッション3語フラッシュ復習）＋終了3秒前 `countdown_321.mp3` 発火＋YouTubeチャプター計算
  - `audio_builder.py`：Shorts用BGM不使用。`assets/pomodoro_bgm/focus/`（5曲）を3秒クロスフェード＆`loudnorm=I=-18` 音量均一化、`break/`（3曲）へ自動切替。インラインゼロI/O・バイノーラルビート（集中＝α波10Hz / 休憩＝θ波6Hz）、極小自然音ベッド（`0.08`）、カウントダウン中BGM 28%自動ダッキング、`mutagen` サブミリ秒曲長計測
  - `frame_renderer.py`：1920×1080 3場面別レイアウト（シンプルIntro／2カラムFocus／開放的Break＋ラスト18秒Quick Review）、等幅固定タイマー数字（ブレなし）、2倍スーパーサンプリングAA円形リング＆先端ドット、3秒アクティブ・リコール訳表示、スライド＆フェード文字アニメ（明滅バグ修正済み）、全面 `FOCUS TIME` / `BREAK TIME` トランジションカード、OpenCV SIMD YUV420P変換＆高速ブレンド
  - `renderer.py`：マルチプロセス並列チャンク分割（トランジション安全スナップ）→ `-c:v copy` 無劣化結合＋AAC 192kbps（デフォルト8fps・YUV420P直パイプ）
  - `thumbnail.py`：1280×720 v3モダン高CTRサムネイル（写真フルブリード＋NotoSansJP Black＋ソフト影＋右上円形タイマー＋右下タイムスタンプ回避）
  - `metadata.py` / `pipeline.py`：チャプター・登場名言一覧・バイノーラル注記・自習室チェックイン固定コメント自動生成＋FFprobe検証
- **データバンク＆素材**
  - `input/pomodoro/vocab_bank.json`：全1,324語（`ukaru-eigo.com/teppeki-target-dup-list/` より `scripts/import_vocab_list.py` で取り込み済み）
  - `input/pomodoro/quotes_bank.json`：全30名言（Googleスプレッドシート `18-tdJ_8Nre1GqlY6ACIvjIJpzP2E-CLsZ4wao03v_10` より同期＋語彙メモ付与済み）
  - `input/pomodoro/presets.json`：`demo_2min` / `morning_1h_25x2` / `midnight_2h_25x4` / `exam_2h_50x2`
  - `assets/pomodoro_bg/`：計34枚（アップロード9枚＋Unsplash 23枚＋生成2枚）
  - `assets/pomodoro_bgm/focus/`：5曲 / `assets/pomodoro_bgm/break/`：3曲
  - `assets/pomodoro_ambient/`：8ファイル（雨音2種・焚き火・波音・滝・ピンク/ホワイトノイズ等）
  - `assets/sfx/countdown_321.mp3`：3-2-1-ポーン音源（鐘の音は廃止済み）
- **クラウド完全無料・毎週無人自動化一式**
  - `.github/workflows/pomodoro_factory.yml`（`auto` 連番モード＆手動並列バッチ両対応）
  - `scripts/r2_sync.py`（Cloudflare R2 素材同期＆ `state.json` 話数管理）
  - `cloud/cloudflare-cron-worker/`（毎週日曜10:00 JSTに `workflow_dispatch` を発火）
  - 詳細手順：`docs/POMODORO_CLOUD_SETUP.md`
- **自動テスト**：`python -m pytest tests/test_pomodoro.py -v`（5 passed, 3 subtests passed）

### 完成済みの本番1時間動画（予約投稿待ち）
- **動画**：`output/pomodoro/pomodoro_morning_1h_25x2_ep01_20261217_014825.mp4`（60分15秒 / 286.85 MB）
- **サムネ**：`output/pomodoro/thumb_pomodoro_morning_1h_25x2_ep01_20261217_014825.png`
- **メタデータ**：`output/pomodoro/meta_pomodoro_morning_1h_25x2_ep01_20261217_014825.txt`
- **本番専用アップロードCSV**：`output/pomodoro/publish_queue.csv`（デモ動画を除外し本番1本のみ格納済み）

---

## 2. 次にやること（優先順）

1. **YouTube OAuth を「本番公開（In Production）」に切替＆第1弾を予約投稿**
   - Google Cloud Console → OAuth同意画面 → ステータスを「テスト」→「本番公開」へ変更（7日失効を永久解消・個人利用は審査不要）
   - 実行コマンド：
     ```powershell
     python scripts/youtube_upload_longform.py --csv output/pomodoro/publish_queue.csv --start-date 2026-12-18 --time 18:00 --limit 1
     ```
2. **新規 Private GitHub リポジトリ作成＆クラウド自動化の本番開通**
   - ⚠️ **重要**：現在 `git remote origin` が別リポジトリ（`https://github.com/ahoso-bot/senkyolog.git`）を向いています（コミット0件）。必ず `english-shorts` 用の新規Privateリポジトリを作成して `git remote set-url origin <新URL>` してからpushすること。
   - `.gitignore` は `config/youtube_*.json` および `assets/pomodoro_*` を除外済みで安全。
   - `docs/POMODORO_CLOUD_SETUP.md` に沿って R2 `push-assets` → GitHub Secrets登録 → Cloudflare Worker `npx wrangler deploy`。
3. **第2弾（2時間版 `midnight_2h_25x4` No.51〜150）の生成＆既存Shortsからの関連動画リンク設置**
   ```powershell
   python scripts/produce_pomodoro.py --preset midnight_2h_25x4 --episode 2 --vocab-start 51 --workers 2 --output-fps 8
   ```

---

## 3. よく使うコマンド早見表

```powershell
# 自動テスト（回帰テスト含む）
python -m pytest tests/test_pomodoro.py -v

# 短尺デモ確認（約55秒で完了）
python scripts/produce_pomodoro.py --preset demo_2min --episode 1 --workers 2 --output-fps 8 --force

# 本番1時間／2時間動画の生成
python scripts/produce_pomodoro.py --preset morning_1h_25x2 --episode 2 --vocab-start 51
python scripts/produce_pomodoro.py --preset midnight_2h_25x4 --episode 3 --vocab-start 101 --speak-quotes

# 単語リスト再インポート（全1,324語）
python scripts/import_vocab_list.py
```
