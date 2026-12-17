/**
 * Zero-cost Cloudflare Worker Cron Trigger for Unattended Weekly Pomodoro Production.
 *
 * Bypasses GitHub Actions' 60-day inactivity disable rule and private-repo cron limits
 * by calling GitHub's `workflow_dispatch` REST API every week on schedule.
 *
 * Required Secrets (set via `npx wrangler secret put <NAME>`):
 *   GITHUB_PAT    Fine-grained Personal Access Token with Actions: Read & Write permission
 *   GITHUB_OWNER  Your GitHub username or org
 *   GITHUB_REPO   Your repository name (e.g. english-shorts)
 */

export default {
  async scheduled(event, env, ctx) {
    const token = typeof env.GITHUB_PAT?.get === "function"
      ? await env.GITHUB_PAT.get()
      : env.GITHUB_PAT;
    if (!token) {
      throw new Error("GITHUB_PAT secret is missing or empty.");
    }
    const url = `https://api.github.com/repos/${env.GITHUB_OWNER}/${env.GITHUB_REPO}/actions/workflows/pomodoro_factory.yml/dispatches`;

    const payload = {
      ref: env.GITHUB_BRANCH || "main",
      inputs: {
        preset: env.POMODORO_PRESET || "auto",
        vocab_bank: env.VOCAB_BANK || "auto",
        episodes: "auto",
        batch_size: env.BATCH_SIZE || "3",
        vocab_step: env.VOCAB_STEP || "50",
        upload_to_youtube: "true",
        publish_time: env.PUBLISH_TIME || "18:00",
        interval_hours: env.INTERVAL_HOURS || "56",
      },
    };

    const res = await fetch(url, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "pomodoro-cron-worker/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      const errText = await res.text();
      throw new Error(`GitHub workflow_dispatch failed (${res.status}): ${errText}`);
    }
    console.log("Triggered pomodoro_factory.yml successfully:", JSON.stringify(payload.inputs));
  },
};
