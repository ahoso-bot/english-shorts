# ポモドーロ動画 完全無料・毎週完全無人クラウド量産ガイド

**月額0円**で毎週自動的に連番エピソード（`#02` → `#03` → `#04`…）を生成し、YouTubeへ予約投稿まで完結させる構成のセットアップ手順です。

---

## 全体アーキテクチャ（完全無料枠）

1. **Cloudflare Workers Cron（無料）**：毎週日曜 10:00 JST に GitHub API（`workflow_dispatch`）を自動発火（GitHub Actions の「60日停止／Private cron制限」を完全回避）
2. **GitHub Actions Private Repo（月2,000分無料）**：Ubuntu 4コア上で YUV420P＋4並列チャンクレンダリング（1時間動画1本 ≒ 約5〜8分）＆ YouTube予約投稿
3. **Cloudflare R2（10GB無料・転送料$0）**：250MBの背景写真・BGM・自然音と進捗ファイル `pomodoro/state.json`（次回話数・単語開始No.）を保管

---

## 初回セットアップ（約5分）

### Step 1：YouTube OAuthを「7日失効なし」にする（最重要）
1. Google Cloud Console → **APIs & Services → OAuth consent screen（Google Auth Platform）** を開く
2. 公開ステータスを **「テスト（Testing）」→「本番公開（In Production）」** に切り替える
   - ※個人チャンネル運用ならGoogle本審査は不要です。
3. ローカルで一度だけ再認証して新しい `config/youtube_token.json` を発行：
   ```powershell
   python scripts/youtube_upload_longform.py --csv output/pomodoro/publish_queue.csv --start-date 2026-12-18 --time 18:00 --limit 1
   ```
   （警告画面が出たら「詳細 → 安全ではないページへ移動」で許可）

### Step 2：Cloudflare R2 バケット作成＆素材アップロード
1. Cloudflareダッシュボード → **R2** → バケット作成（例：`english-shorts-assets`）
2. R2 APIトークン（Object Read & Write）を発行し、ローカルで環境変数を設定して素材を一括送信：
   ```powershell
   $env:R2_ENDPOINT_URL="https://<ACCOUNT_ID>.r2.cloudflarestorage.com"
   $env:R2_ACCESS_KEY_ID="..."
   $env:R2_SECRET_ACCESS_KEY="..."
   $env:R2_BUCKET_NAME="english-shorts-assets"
   pip install boto3
   python scripts/r2_sync.py push-assets
   ```

### Step 3：GitHub Secrets の登録
GitHubの Private リポジトリ → **Settings → Secrets and variables → Actions** に以下6つを登録：
- `YOUTUBE_CLIENT_SECRET_JSON`（`config/youtube_client_secret.json` の全文）
- `YOUTUBE_TOKEN_JSON`（Step 1 で更新した `config/youtube_token.json` の全文）
- `R2_ENDPOINT_URL` / `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY` / `R2_BUCKET_NAME`

### Step 4：Cloudflare Workers 毎週Cronのデプロイ
```powershell
cd cloud/cloudflare-cron-worker
npx wrangler login
npx wrangler secret put GITHUB_PAT     # Actions: Read & Write 権限のFine-grained PAT
npx wrangler secret put GITHUB_OWNER   # あなたのGitHubユーザー名
npx wrangler secret put GITHUB_REPO    # リポジトリ名（例: english-shorts）
npx wrangler deploy
```

これで毎週日曜 10:00 JST に自動で次エピソードが生成され、サムネ・チャプター付きでYouTubeへ予約投稿され、R2上の `state.json` が自動で `+1` されます！
