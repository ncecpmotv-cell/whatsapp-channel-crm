# Roadmap

The only backlog for this project. An item that is not here does not exist; an item that
ships moves to **Done** with a link to its [`docs/features/`](docs/features/) page and a
`CHANGELOG` entry.

**Rules of the road**

1. **Data before features.** Anything that claims to improve content must be explainable by
   `content_insights` / `posting_times` output.
2. **No new runtime dependency on the phone.** A feature that needs one ships as an optional
   integration, not in the core path.
3. **Every item names its acceptance test.** "Looks better" is not acceptance.
4. **One item in `Now` at a time.** Parallel work happens in `Next` only when the files do
   not overlap.

Legend: **S** = one sitting (≤ 1 h) · **M** = a day · **L** = a week.

---

## Now — v2.1 "Agent that plans with data"

### R-05 — Content Strategist skill pack  ·  S  ·  `status:done` ✅
A skill for PicoClaw that encodes the weekly loop (measure → diagnose → plan → draft) so the
agent follows the same method every time instead of improvising.

- **Acceptance:** the skill is installed by `scripts/install.sh`, `picoclaw skills list`
  shows it, and a scripted prompt produces a plan whose items cite `content_insights`
  numbers.
- **Files:** `picoclaw/skills/content-strategist/SKILL.md`, `scripts/install.sh`,
  `docs/features/0005-content-strategist-skill.md`.

### R-06 — Free search adapter (Exa or Firecrawl)  ·  S  ·  `status:proposed`
Read-only research so topics are grounded in current sources, not model memory.

- **Acceptance:** with a free-tier key, `picoclaw mcp test exa` exits 0 and the agent quotes
  a source URL in a plan.
- **Blocked by:** owner key. Fallback: Firecrawl (1,000 credits/month free).

### R-07 — Plan → batch drafts  ·  M  ·  `status:proposed`
One MCP call that turns a structured plan (array of items) into N drafts with titles, bodies,
types and proposed times, all in `draft`.

- **Acceptance:** a 4-item plan creates exactly 4 drafts, none `scheduled`, and a re-run with
  the same plan id does not duplicate (idempotency key).
- **Why not now:** needs an idempotency column; schema change requires its own feature page.

---

## Next — v2.2 "Closer to the publishing decision"

### R-44 — Channel-JID guard  ·  S  ·  `status:in-progress`
An abbreviated example (`1203630...@newsletter`) reached GOWA and returned
`500 invalid JID: unexpected number of dots`. Reject malformed addresses at every boundary,
name the real channel JID in the error, and fail permanently instead of retrying.

- **Acceptance:** `wa_send` with the placeholder returns `isError` naming
  `120363409750144525@newsletter` without a gateway call; a stored bad row becomes `failed`
  with an Arabic reason and zero retries; `channel_info` returns `jid`; 126 tests pass.
- **Files:** `bridge/jids.py`, `bridge/mcp.py`, `bridge/service.py`, `bridge/crm.py`,
  `bridge/tests/test_jids.py`, `docs/features/0035-channel-jid-guard.md`.

| ID | Item | Effort | Why now |
|---|---|---|---|
| R-08 | **Weekly digest to Telegram** — a Monday 08:00 job that posts last week's numbers and the top/bottom posts | S | closes the loop without opening the UI |
| R-09 | **A/B variants** — two drafts for one slot, pick the winner by early views | M | turns `content_insights` into a decision, not a report |
| R-10 | **Multi-channel** — `NEWSLETTER_JIDS` already plural; make the UI/agent address a channel explicitly | M | the schema supports it; the UI assumes one |
| R-11 | **CSV export** of posts + metrics | S | owners want Excel; no API needed |

## Later — v3 "Beyond one phone"

| ID | Item | Notes |
|---|---|---|
| R-12 | Telegram channel as a second publishing target | needs a Telegram bot with channel admin rights; same approval model |
| R-13 | Auto-schedule to the best slot | only after R-09 has enough data; must stay a *proposal* |
| R-14 | Team roles (reviewer vs publisher) | replaces the shared token; needs a real user table |

---

## Done

| ID | Item | Version | Record |
|---|---|---|---|
| R-01 | Content pipeline with human approval | v2.0.0 | [0001](docs/features/0001-content-pipeline.md) |
| R-02 | Authenticated media + previews + CLS fix | v2.0.0 | [0003](docs/features/0003-media-and-security.md) |
| R-03 | `content_insights` + `posting_times` | v2.1.0 | [0002](docs/features/0002-mcp-analysis-tools.md) |
| R-04 | One-command installer | v2.0.0 | [0004](docs/features/0004-one-shot-installer.md) |
| R-05 | Content Strategist skill pack | v2.1.0 | [0005](docs/features/0005-content-strategist-skill.md) |
| R-15 | Phone start script: idempotent, ordered, honest | v2.1.1 | [0006](docs/features/0006-phone-start-script.md) |
| R-16 | Run the whole stack on the phone (no server containers) | v3.0.0 | [0007](docs/features/0007-stack-on-the-phone.md) |
| R-17 | Notifications for every content event | v3.1.0 | [0008](docs/features/0008-notifications.md) |
| R-18 | Push notifications to the phone | v3.2.0 | [0009](docs/features/0009-push-notifications.md) |
| R-19 | Installer provisions Tailscale end-to-end | v3.2.0 | [0010](docs/features/0010-installer-tailscale.md) |
| R-20 | `doctor.sh` health sweep for developers | v3.3.0 | [0011](docs/features/0011-doctor-script.md) |
| R-21 | Topic intelligence: `content_gaps` + `semantic_search` | v3.4.0 | [0012](docs/features/0012-topic-intelligence.md) |
| R-22 | `edge-mcp` Worker: extract + search over MCP | v3.5.0 | [0013](docs/features/0013-edge-mcp.md) |
| R-23 | Weekly plan object + approval + Sunday digest | v3.6.0 | [0014](docs/features/0014-weekly-plan-and-digest.md) |
| R-24 | Attach media, lint before publishing, best slot | v3.7.0 | [0015](docs/features/0015-media-lint-slot.md) |
| R-25 | Verified backups + watchdog | v3.8.0 | [0016](docs/features/0016-backups-and-watchdog.md) |
| R-26 | Growth history, daily brief, proactive plan | v3.8.0 | [0017](docs/features/0017-growth-brief-proactive.md) |
| R-27 | Search page, media library, A/B variants | v3.8.0 | [0018](docs/features/0018-search-media-variants.md) |
| R-28 | Off-site encrypted backups + status + Workers AI | v4.0.0 | [0019](docs/features/0019-edge-backups-status-ai.md) |
| R-29 | Brand kit as data + agent guardrails | v4.0.0 | [0020](docs/features/0020-brand-kit.md) |
| R-30 | Cost guardrails: hard caps, `/usage`, list-based retention | v4.0.2 | [0021](docs/features/0021-cost-guardrails.md) |
| R-31 | Trend radar (edge cron) + reporting board on `/ui` | v4.1.0 | [0022](docs/features/0022-radar-and-reporting-board.md) |
| R-32 | Editorial board + `AGENT_TOKEN` human-only gate | v4.2.0 | [0023](docs/features/0023-editorial-board-and-agent-guard.md) |
| R-33 | Identity editable in the UI + machine-readable visual spec | v4.3.0 | [0024](docs/features/0024-editable-identity-and-visual-spec.md) |
| R-34 | Fast playbooks: reply-desk · hook-lab · repurpose · publish-runbook | v4.4.0 | [0025](docs/features/0025-fast-agent-playbooks.md) |
| R-35 | Skill library (10 waves, 27 skills) + free remote MCP servers | v4.15.0 | [0026](docs/features/0026-skill-library-ten-waves.md) |
| R-36 | Orchestration layer + strategy skills + capabilities page | v4.16.0 | [0027](docs/features/0027-orchestration-layer.md) |
| R-37 | Two free models with a one-command fallback + token knobs | v4.17.0 | [0028](docs/features/0028-free-models-and-fallback.md) |
| R-38 | Automatic model failover (no gateway) + FreeRide evaluation | v4.18.0 | [0029](docs/features/0029-model-failover.md) |
| R-39 | FreeRide gateway on the phone under runit (proot Debian) | v4.19.0 | [0030](docs/features/0030-freeride-on-the-phone.md) |
| R-40 | Remote UI access across two tailnets (SSH tunnel + serve) | v4.20.0 | [0031](docs/features/0031-remote-access-tunnel.md) |
| R-41 | Settings page for the agent's model (FreeRide ↔ Direct) | v4.21.0 | [0032](docs/features/0032-settings-model-switch.md) |
| R-42 | Agent persona files for the nonprofit-AI channel | v4.22.0 | [0033](docs/features/0033-agent-persona-nonprofit-ai.md) |
| R-43 | Visual identity on-device + daily 3-item mix | v4.23.0 | [0034](docs/features/0034-visual-identity-and-daily-mix.md) |
| R-44 | Channel-JID guard (reject abbreviated addresses before GOWA) | v4.23.1 · pending device deploy | [0035](docs/features/0035-channel-jid-guard.md) |
| R-45 | Customer desk: full profile, PicoClaw classification, human quick reply, no forwards metric | v4.24.0 | [0036](docs/features/0036-customer-desk.md) |
| R-46 | Single publish: serialize the outbox and make claim atomic | v4.25.0 | [0037](docs/features/0037-single-publish.md) |
| R-47 | WhatsApp-native voice: platform markers and less academic copy | v4.25.0 | [0038](docs/features/0038-whatsapp-voice.md) |
| R-48 | Premium RTL UI: quiet operations system, Tajawal, mobile nav | v4.26.0 | [0039](docs/features/0039-premium-rtl-ui.md) |

---

## How an item moves

1. Open an issue with the roadmap id in the title (`R-07: plan → batch drafts`) and the
   `status:proposed` label.
2. On start: label `status:in-progress`, create `docs/features/000N-<slug>.md` from the
   template **with the Verify section written first** (what will prove it).
3. On merge: label `status:done`, add the row to **Done**, add a `CHANGELOG` entry.
4. `scripts/check_docs.py` (CI) rejects a feature page whose roadmap id is missing here, or
   a roadmap link that points at a file that does not exist.
