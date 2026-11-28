# GitHub Cost Tracker
Read-only GitHub Actions and billing tracking. Private Telegram delivery. No local computer needed.

## Setup
1. Settings → Secrets and variables → Actions: add GH_TOKEN_985 (fine-grained, all repositories, Actions/Metadata/Plan read).
2. Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID for an authorized private chat; start the bot first. Never put credentials in source.
3. Actions → GitHub Cost Tracker → Run workflow → verify. AFK optional for initial verification.
4. Add GH_TOKEN_AFK after 985 succeeds; rerun verify. Then run report.
5. Only after successful acceptance create Actions variable TRACKER_ENABLED=true. Schedule: 09:00 Istanbul daily, Monday weekly, first day monthly. GitHub may delay or disable schedules after inactivity.

## Accounting
Official Actions net usage from enhanced billing API (UTC month); not a final invoice. Missing data unknown. Exact quota alerts not implemented. Public standard hosted job estimate uses current published rates (2026-11-28) and current visibility; historical visibility may differ. Private gross estimate is not actual charges. Unknown/self-hosted/larger runners excluded. Job completion date in Istanbul; seven-day creation lookback; request/time limits and pagination may produce partial reports. No historical persistence, paid runners, private report logs or artifacts. No untrusted PR execution; protect main and review changes.

https://docs.github.com/en/billing/reference/actions-runner-pricing
https://docs.github.com/en/rest/billing/usage#get-billing-usage-report-for-a-user
