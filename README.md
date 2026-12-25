# Comet Business Assist

Local-first, extensible business automation. Version 0.1 is the Social Media Manager foundation: it turns business context, provided analytics, and optional public competitor feeds into ranked ideas, a script, a shot list and a recording request.

## Quick start

Requires Python 3.11+.

```sh
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m comet
```

Open http://127.0.0.1:8000. Create a business, enter its context/analytics, then select **New workflow**. The default preview mode produces transparent template content without invoking an AI API. It does not claim to have researched trends when no evidence exists.

### Enable local AI (optional, no API key)

Install Ollama from its official project, start its local service, and pull a model that fits your computer, for example `ollama pull llama3.2:3b`. Copy `.env.example` to `.env`, set `COMET_MODEL=ollama` and the correct `COMET_OLLAMA_MODEL`, then restart Comet. Inference runs on your computer, not a paid endpoint. The selected model license and hardware requirements apply. Model output is validated, but review all generated claims and scripts. Model availability and quality depend on your installation.

### Live competitor research

Set `COMET_ENABLE_RESEARCH=true` and add public YouTube channel IDs (UC followed by 22 characters) to the business profile. The researcher tries the public channel feed, with bounded downloads, no redirects, and a timeout. Feed failures are surfaced rather than fabricated. It reads titles and links, not competitor retention data or footage. Enter your own video analytics manually as JSON (an array of title, views, optional likes and retention percentage). Paste relevant research and product facts into the notes. No web-wide trend search or social API is enabled yet.

### Email

Recording requests appear in the local inbox and email outbox. To enable actual single-recipient email notifications, set COMET_EMAIL_ENABLED=true and configure the SMTP fields in .env for a permitted mail account. Use your own recipient and verify provider terms/charges. TLS is required. Do not commit .env. If delivery becomes uncertain, check your email manually; the system does not automatically repeat the send.

### Local scheduling

Turn on the profile's schedule to create a workflow immediately and then at intervals based on videos per week. The local app must be running for scheduled work; missed intervals are not replayed in a burst. Jobs are stored in SQLite under data/. Stop the process before copying the database for a backup. Only run one process using a given database. Keep the app bound to localhost; it has no multi-user authentication.

### Tests

```sh
python -m pip install httpx
python -m unittest discover -s tests -v
node --check comet/static/app.js
```

A manually triggered GitHub Actions workflow runs these checks. It does not run the AI workload or host the app. Configure your GitHub Actions usage budget to prevent overage charges before invoking it.

## Scope and limitations

- Implemented: business profiles, local scheduling/queue, manager registry, checkpointed research-to-script workflow, dashboard/inbox, email outbox and optional SMTP, local-model adapter.
- No paid model endpoints, no external paid-service fallback, no supplied credentials, no cloud deployment.
- Video uploads/rendering, semantic assets, web-browser agent, automated publishing and live platform analytics are future milestones. Marking a task recorded is a status update, not a video upload.
- Social media integrations will use supported APIs and human approval, not spam or platform-rule bypasses.
- SQLite and a single worker are appropriate for local development. Public deployment requires authentication, an external database, dedicated workers, durable object storage, and security review.

See [architecture](docs/architecture.md).
