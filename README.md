# GitHub Cost Tracker
Read-only GitHub Actions and billing tracking. Optional private Telegram delivery; private on-demand dashboard. No local computer needed.

## Setup
1. Settings → Secrets and variables → Actions: add GH_TOKEN_985 and GH_TOKEN_AFK (read-only Actions, Metadata and billing access).
2. Optional: add both TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID for an authorized private chat. They are optional for scheduled and explicitly requested reports. Never put credentials in source.
3. Actions → GitHub Cost Tracker → Run workflow → verify. Both accounts must pass. Verification never sends a notification, regardless of Telegram configuration; report mode without Telegram still generates the full report. Detailed billing data is available on the authenticated dashboard on demand.
4. After both accounts pass verification, the daily 09:00 Istanbul schedule runs by default. Set Actions variable TRACKER_ENABLED=false to pause scheduled checks; manual verification remains available. Scheduled runs generate the full report and save it to private PostgreSQL using REPORT_DATABASE_URL configured in Actions and Render; a missing storage connection fails the scheduled run. No private report content is logged. Telegram is used only if already configured. The dashboard displays the latest persisted scheduled report after authentication. GitHub may delay or disable schedules after inactivity.

## Accounting
Official Actions net usage from enhanced billing API (UTC month); not a final invoice. Missing data unknown. Exact quota alerts not implemented. Public standard hosted job estimate uses current published rates (2026-11-28) and current visibility; historical visibility may differ. Private gross estimate is not actual charges. Unknown/self-hosted/larger runners excluded. Job completion date in Istanbul; seven-day creation lookback; request/time limits and pagination may produce partial reports. Scheduled reports are stored privately in PostgreSQL; no paid runners, private report logs or artifacts. No untrusted PR execution; protect main and review changes.

https://docs.github.com/en/billing/reference/actions-runner-pricing
https://docs.github.com/en/rest/billing/usage#get-billing-usage-report-for-a-user
