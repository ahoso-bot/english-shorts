# 英語学習YouTube Shorts 全自動制作システム

1文の英文を入力するだけで、文法・構文解析、日本語解説台本作成、音声合成（日本語男性ナレーション＆英語発音）、視覚的な図解カード生成、スタイリッシュなASS字幕合成、BGM挿入、動画レンダリング、そしてFFprobeによる自動品質検査までを一貫して自動実行するWindows対応システムです。

---

## 1. 特徴と動画仕様

- **モード**: 高刺激・高維持率モード（High-Stimulus & High-Retention Engine）
- **動画形式**: 1080×1920（アスペクト比 9:16 縦型Shorts動画）
- **フレームレート**: 30fps
- **コーデック**: 映像 H.264 (libx264) / 音声 AAC (192kbps, 48kHz)
- **標準尺**: **25〜35秒**（平均30秒前後の黄金比テンポ）
- **ビート切り替え**: **1〜2秒ごとに画面と効果音がダイナミックに変化**（1動画あたり12〜16ビート）
- **文字演出**:
  - キネティック・タイポグラフィ（画面中央に巨大フォントで要点のみをフォーカス表示）
  - Pop、Zoom In/Out、Word Highlight、Shake（ツッコミ・誤認回避）、Flash Transition
- **音響演出**:
  - 提供効果音・和太鼓・シャキーン・ジャン！・ひらめき・ツッコミ等のSEとカット割りがミリ秒精度で同期
  - 日本語ナレーション：明るくテンポのよい男性音声（`ja-JP-KeitaNeural` / 速度 +20%）
  - 英語読み上げ：自然で明瞭な男性音声（`en-US-GuyNeural` / 速度 +10%）
- **字幕**:
  - ASS字幕による画面下部セーフゾーンへの強調カラー装飾
- **品質検査**:
  - FFprobeによる解像度・フレームレート・音声トラック・動画尺・黒画面検知の自動合否判定

---

## 2. ディレクトリ構成

```text
english-shorts/
  README.md                     # 本ドキュメント
  requirements.txt              # 依存ライブラリ一覧
  .env.example                  # 環境変数テンプレート
  .gitignore                    # Git追跡除外設定
  config/
    settings.json               # システム設定（動画・音声・色・フォント）
  input/
    sentences.txt               # バッチ処理用英文リスト
  output/
    videos/                     # 完成した縦型MP4動画
    audio/                      # シーン別音声（日本語・英語）
    subtitles/                  # 生成されたASS字幕ファイル
    scripts/                    # 構文解析・台本JSONファイル
    logs/                       # 実行ログ・品質検査JSONログ
    visuals/                    # 各シーンの1080x1920図解PNG素材
  src/
    __init__.py
    main.py                     # 全自動制作メインパイプライン / CLI
    config.py                   # 設定管理・バイナリ自動検出
    english_analyzer.py         # 英文法解析・Gemini API連携モジュール
    script_generator.py         # 5シーン教育台本生成・JSON Schemaバリデータ
    tts/
      __init__.py               # TTSエンジンファクトリ
      base.py                   # TTS抽象基底クラス & 音声長計測
      japanese_tts.py           # 日本語男性音声合成（Edge-TTS / SAPI）
      english_tts.py            # 英語男性音声合成（Edge-TTS / SAPI）
    visuals/
      __init__.py
      background.py             # 背景・カード・バッジ・フォント描画
      diagrams.py               # 構文分解・各シーンの教育図解レンダラー
      animations.py             # アニメーション・フィルタ生成
    subtitles/
      __init__.py
      ass_generator.py          # ASS字幕ファイル生成モジュール
    renderer/
      __init__.py
      timeline.py               # 音声・映像・字幕同期タイムラインビルダー
      ffmpeg_renderer.py        # FFmpeg動画・音声合成レンダラー
    validator/
      __init__.py
      video_validator.py        # FFprobeによる動画品質自動検査
  tests/
    test_script_generator.py
    test_tts.py
    test_subtitles.py
    test_visuals.py
    test_timeline.py
    test_validator.py
```

---

## 3. 環境要件とセットアップ

### 必要要件
- **OS**: Windows 10 / 11 (64bit)
- **Python**: Python 3.10〜3.14 (検証済み: Python 3.14.6)
- **FFmpeg & FFprobe**: システムPATHまたはWinGet導入環境（`libass` フィルタ有効ビルド）

### インストール手順

1. 依存ライブラリのインストール:
```powershell
python -m pip install -r requirements.txt
```

2. 環境変数の設定（任意）:
Gemini APIキーを使用して未知の英文を動的解析する場合は、`.env` ファイルを作成してください。
```powershell
Copy-Item .env.example .env
```
`.env` 内にキーを記述:
```text
GEMINI_API_KEY=AIzaSy...
```
※ APIキー未設定の場合でも、ベンチマーク英文やルールベース構文解析による自動フォールバックが稼働し、オフラインでも動画生成が可能です。

---

## 4. 実行方法

### ① 英文を直接指定して生成する場合（推奨）

```powershell
python -m src.main --text "This is the least you can do to help yourself."
```

### ② テキストファイルから一括生成する場合

`input/sentences.txt` に1行1文で英文を記述し、以下を実行します:

```powershell
python -m src.main --input input/sentences.txt
```

---

## 5. 動画の標準5シーン構成

| Scene | 名称 | 内容 | 主な表示要素 |
| :---: | :--- | :--- | :--- |
| **1** | **Hook** | 視聴者への問いかけ・英文提示 | 英文大文字カード、ターゲット英文の発音、導入ナレーション |
| **2** | **Meaning** | 全体の日本語訳・直訳との対比 | 自然な意訳カード、直訳との比較（「最も少ない」→「最低限」） |
| **3** | **Key Expressions** | 重要表現の深掘り | ① `the least`（最低限のこと）、② `help yourself`（自分で何とかする） |
| **4** | **Syntax Analysis** | 構文・文法の視覚的分解 | 主節S+V+C、関係代名詞that省略、目的を表す不定詞バッジ |
| **5** | **Summary** | 最重要ポイントのまとめ | `the least you can do`の総括、英文リピート読み上げ |

---

## 6. 自動検査（Quality Validator）の検査項目

動画生成直後に `FFprobe` を呼び出し、以下の全項目を自動検査します。

1. **ファイル存在・容量**: 生成ファイルが存在し、破損や空ファイルでないこと
2. **解像度**: `1080 x 1920` （縦型Shorts）に完全一致していること
3. **フレームレート**: `30 fps` であること
4. **音声トラック**: AACステレオ音声トラックが存在すること
5. **動画尺**: 許容範囲（20〜60秒）内、目標30〜45秒に収まっていること
6. **黒画面検知**: `blackdetect` フィルタにより、映像が黒画面のまま停止していないこと
7. **検査ログ保存**: 検査結果を `output/logs/log_<timestamp>.json` に自動記録

---

## 7. トラブルシューティング（エラー時の原因と対処方法）

| 症状 / エラー | 考えられる原因 | 対処方法 |
| :--- | :--- | :--- |
| `Could not probe audio duration` / `FFmpeg not found` | FFmpegまたはFFprobeがPATHに見つからない | FFmpegがインストールされているか確認してください。WinGet経由（`winget install Gyan.FFmpeg`）でインストールされている場合は自動検出されます。 |
| `Edge-TTS failed` / ネットワークエラー | インターネット接続が切断されている、またはプロキシ等でブロックされた | ネットワーク接続を確認してください。本システムは自動でWindows標準音声（SAPI）にフォールバックします。 |
| `Video duration exceeds maximum allowed` | 台本のナレーションが長すぎる | `config/settings.json` の `rate_ja`（ナレーション速度）を速くするか、台本を短く調整してください。標準で40秒前後に最適化されています。 |
| `UnicodeDecodeError` / 文字化け | Windowsの標準コードページ（Shift-JIS）による影響 | 本システムはすべてのファイル入出力（スクリプト・ASS字幕・ログ）を `utf-8` で明示的に処理しています。エディタでもUTF-8で保存してください。 |

---

## 8. テストの実行

全単体テスト（台本生成、TTS、字幕、図解描画、タイムライン、バリデータ）を実行する場合:

```powershell
python -m unittest discover tests
```
全13件のテストが正常にパスすることを確認済みです。
