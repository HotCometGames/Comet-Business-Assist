# Railway deployment: single-owner pilot

The repository includes a Dockerfile and railway.toml. The app is not hosted by GitHub Actions; Railway builds from GitHub. Keep the source repository private.

1. Use a Railway Free workspace, without enabling a paid subscription, and confirm current free usage limits at https://railway.com/pricing. Free usage is limited, not guaranteed to cover a continuously active service. Monitor the usage dashboard. Do not add paid resources.
2. Create a service from the private GitHub repository, branch main. Attach one persistent volume at `/data`. Railway provides the volume mount environment variable; do not fake it. Use one replica and one app process.
3. Generate a public Railway HTTPS domain in the service networking settings.
4. Set private service variables:

| Variable | Value |
|---|---|
| COMET_DEPLOYMENT | railway |
| COMET_PUBLIC_HOST | generated domain hostname (without https:// or slash); optional if Railway supplies RAILWAY_PUBLIC_DOMAIN |
| COMET_ACCESS_KEY | unique randomly generated secret, at least 32 characters |
| COMET_MODEL | preview |
| COMET_ENABLE_RESEARCH | false |
| COMET_EMAIL_ENABLED | false |
| COMET_SCHEDULER_TOKEN | optional, separate random secret, at least 32 characters |

Generate each secret independently with `python -c "import secrets; print(secrets.token_urlsafe(32))"` locally. Never commit or send the secrets in chat. The app intentionally refuses to start in Railway mode if the host, login key or persistent volume is missing. Redeploy once these are configured.

5. Open the generated HTTPS URL on a desktop or iPad and sign in with the access key. Create a profile and run a preview workflow. Preview outputs are templates, not live model inference.
6. Verify that a redeploy preserves your profile and workflow rows. The health endpoint is public but reports only basic availability.

## Scheduling and free usage

The in-process scheduler runs when the service is awake. An optional external scheduler can POST to `https://YOUR_HOST/api/scheduler/tick` with the header `Authorization: Bearer YOUR_SCHEDULER_TOKEN` to check for due jobs (e.g. every few hours). Do not put the token in a URL. It is independent of the dashboard login. Duplicate queued/running work is suppressed. Free services can sleep, experience delays or exhaust allowances; no guarantee of continuous or timely execution. Check Railway's current documentation at https://docs.railway.com/.

## Optional free AI

Preview remains the default. Local Ollama is not viable on this small cloud instance. An experimental adapter for https://ai.tryflama.com/ is included, but its live availability has not been tested. Before enabling, verify current free-only availability, account eligibility and privacy terms. Use only your own authorized free key; do not add billing, buy credits or use someone else's key. Never send confidential data without permission.

Set COMET_MODEL=tryflama, COMET_REMOTE_AI_CONSENT=true, COMET_TRYFLAMA_API_KEY to your own key, and COMET_FREE_AI_DAILY_LIMIT=12 (1–30 attempts/day, persisted in SQLite). It uses a fixed documented model and endpoint, fails on rate limits or errors, and does not automatically fall back to paid services. ChatGPT Plus is not an API entitlement.

## Email and limits

Railway free hosting does not support outbound SMTP. Dashboard notifications and email outbox records still work; actual hosted email delivery requires a separately approved eligible free HTTPS mail API. Local SMTP remains available. Cloud deployment currently rejects SMTP-enabled configuration to avoid unsuccessful sends.

This is a single-owner pilot, not a multi-tenant production service. Do not store customer secrets or sensitive personal data here. Back up the SQLite volume before migrations. Future video editing will need separate rendering workers and object storage; do not add them automatically on a paid plan.
