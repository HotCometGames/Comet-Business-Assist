# Architecture and expansion

Comet is a modular monolith: FastAPI exposes a JSON API and responsive static dashboard; SQLite supplies durable profiles, jobs, workflow snapshots, stage results, an audit log and notification outbox. The background engine claims queued work within a database transaction and passes it to the registered manager. All writes are scoped to explicit profile or job IDs. The first manager is SocialMediaManager.

## Workflow
1. A profile is saved with research notes, optional competitor IDs, and analytics.
2. Manual execution or scheduler snapshots the profile and creates a job (duplicate queued/running jobs for the same manager/profile are suppressed).
3. Research collects provided evidence and optional bounded public feeds.
4. The strategist ranks ideas; the scriptwriter prepares a recording script. Model results must validate against Pydantic schemas. Intermediate stages are checkpointed.
5. The workflow commits the recording request and email outbox row together.
6. The user marks the recording ready or dismisses it. No video is published or sent to social accounts.

Jobs interrupted by restart resume at the last checkpoint up to three attempts. Explicit retry is available for failures. Email is separate from job execution: interrupted/failed sends are flagged uncertain rather than replayed, because SMTP is not exactly-once. Preview output is explicitly labeled, and does not represent live model inference.

## Extension points
- Implement a manager exposing id and run(store, job, model). Register it in core/engine.py, add its permitted API workflow names, and add validated result schema/manager UI.
- Implement provider.generate(role, prompt, fallback) with a verified free-only entitlement and explicit configuration. Current provider choices are deterministic preview, local Ollama and an experimental opt-in TryFlama adapter with persistent daily quota and no paid fallback.
- Add capability tools under managers or shared core where needed. Keep network access narrowly scoped and treat external source text as untrusted data. Models generate structured decisions; conventional code executes permitted actions.
- For assets/video: use a separate worker with bounded input sizes, sandbox media parsing, an object store, rights-cleared inputs, and explicit recording upload. Use validated timeline instructions and conventional rendering.
- For cloud: the Railway pilot uses one process, SQLite on an attached volume, HTTPS single-owner authentication, and an independently authenticated scheduler trigger. For expansion, migrate SQLite to PostgreSQL, implement worker leases, per-workspace authorization, idempotency and object storage. Keep production jobs separate from CI.
- Future business and technology managers must have separate tool permissions and require review for external actions, spending, publishing or code deployment.

## Security
Local HTTP is loopback-only; Railway uses HTTPS with signed HttpOnly sessions, login rate limits, host/origin/request-header validation and no third-party browser scripts. Only the health and login endpoints are public; scheduler requests require a separate bearer token. Local inference is fixed to loopback, the opt-in remote endpoint is fixed to TryFlama, and the feed endpoint is fixed to YouTube; user-supplied websites are reference text, never fetched in this version. Keep private data out of Git and model requests unless authorized. The local model is not assumed to be truthful: all scripts need review.
