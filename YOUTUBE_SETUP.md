# YouTube 予約投稿の初回セットアップ（無料・約3分）

`scripts/youtube_upload.py` を使って動画を自動予約投稿するための、**初回だけの準備手順**です（2回目以降はコマンド1つで全自動になります）。

## 1. Pythonパッケージのインストール（初回のみ）
```powershell
C:\Users\user\AppData\Local\Python\bin\python.exe -m pip install google-api-python-client google-auth-oauthlib google-auth-httplib2
```

## 2. Google Cloud で無料の YouTube API キーを取得
1. [Google Cloud Console](https://console.cloud.google.com/) を開き、新しいプロジェクトを作成（例：`english-shorts-uploader`）。
2. 左メニュー「APIとサービス」→「ライブラリ」から **YouTube Data API v3** を検索して **有効化**。
3. 「APIとサービス」→「OAuth同意画面」：
   - User Type：**外部** を選択して作成
   - テストユーザーに**ご自身のGoogleアカウント**を追加
4. 「認証情報」→「認証情報を作成」→「OAuth クライアント ID」：
   - アプリケーションの種類：**デスクトップ アプリ**
   - 作成後にダウンロードしたJSONファイルを、次のパスに保存：
     `c:\Users\user\english-shorts\config\youtube_client_secret.json`

## 3. 予約投稿の使い方

最初に必ずプロジェクトフォルダへ移動してから実行してください：

### まずはテスト確認（アップロードせずにスケジュール表示）
```powershell
cd C:\Users\user\english-shorts
C:\Users\user\AppData\Local\Python\bin\python.exe scripts/youtube_upload.py --dry-run --start-date 2026-11-26 --time 19:00
```

### 本番の自動予約投稿（毎日19:00に1本ずつ予約）
```powershell
cd C:\Users\user\english-shorts
C:\Users\user\AppData\Local\Python\bin\python.exe scripts/youtube_upload.py --start-date 2026-11-26 --time 19:00 --interval-hours 24
```
- 初回のみブラウザが開いてGoogleログインを求められます（トークンは `config/youtube_token.json` に自動保存され、次回からログイン不要）。
- 投稿済みの動画は `output/uploaded_manifest.json` に記録されるため、**二重投稿されることはありません**。
- YouTube Data API の無料枠は1日あたり約6本までのアップロードに対応しています。
