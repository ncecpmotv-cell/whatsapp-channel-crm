# حالة المشروع — نقطة البداية لأي جلسة جديدة

> اقرأ هذا الملف أولًا، ثم مهارة `whatsapp-channel-crm` (فيها الدروس والمصائد).
> آخر تحديث: 2026-12-04 · آخر دفعة: `4.26.0` (هوية واجهة RTL + تنقّل سفلي).

## ما هو المشروع

CRM خفيف لقناة واتساب: مسودة → معتمد ومجدول → منشور · ملغى، مع واجهة عربية RTL،
و47 أداة MCP لوكيل ذكي (PicoClaw)، وإشعارات جرح + دفع، ويعمل **بالكامل على الجوال**.

## أين يعمل (المصدر الوحيد للحقيقة)

| المكوّن | المكان | العنوان |
|---|---|---|
| الجهاز | HUAWEI **POT-LX1AF** (P Smart 2019) · Termux · aarch64 · 2.7GB | — |
| GOWA (واتساب) | وحدة runit `gowa` · بروتوكول proot · v9.10.0 | `127.0.0.1:3000` |
| CRM + MCP + UI | وحدة runit `crm` · Python 3.14 · stdlib | `127.0.0.1:8085` |
| PicoClaw | وحدة runit `picoclaw` · v0.3.1 (arm64) | `127.0.0.1:18790` |
| tailscaled | وحدة runit `tailscaled` · userspace · **`--statedir` إلزامي** | `~/gowa-espo/var/tailscaled.sock` |
| SSH صيانة | نفق عكسي من الجوال إلى السيرفر | `ssh smartp` (127.0.0.1:2225) |

**الوصول للمستخدم:** https://smartp.tail16a0c8.ts.net — Basic auth `crm` + `BRIDGE_TOKEN`
(في `~/crm/crm.env`).

## المسارات

```
~/crm/                 الكود + DB + media   (bridge/, scripts/, config/)
~/crm/crm.env          أسرار الواجهة (600)  BRIDGE_TOKEN · GOWA_* · PUBLIC_BASE_URL
~/crm/var/crm.db       SQLite (42 منشورًا، 40 منشورًا على القناة + مسودتان)
~/crm/var/media/       وسائط الرفع
~/gowa-espo/           GOWA: bin/whatsapp · storages/ · .env
~/gowa-espo/bin/       whatsapp · tailscale · tailscaled
~/pico/                PicoClaw home: config.json · .security.yml · skills/
~/start.sh             إقلاع مرتّب: infra → gowa → crm → picoclaw + الحالة
~/.termux/boot/00-server.sh   يستدعي ~/start.sh فقط
~/doctor.sh            نسخة من scripts/doctor.sh للفحص السريع
edge/ (في الريبو)      Worker بلا حالة: edge_web_extract · edge_search · edge_status
```

## الحالة المُتحقَّق منها

- الوحدات: `gowa · crm · picoclaw · sshd · rtunnel · tailscaled · crond` تعمل.
- `/health`: `{"ok":true,"crm":true,"origin_guard":{"public_url":true,"tailnet":true},"push":{"enabled":true}}`
- **الخطط**: `crm_plans` + `crm_plan_items` · `crm_save_plan` / `crm_get_plan` /
  `crm_approve_plan` · صفحة `/ui/plan` · تقرير أسبوعي تلقائي الأحد 20:00 (thread داخل الجسر).
- **العمليات**: نسخ احتياطي يومي 03:00 (مُتحقَّق) · حارس كل 5 دقائق · موجز 09:00 ·
  خطة أسبوعية استباقية (cron `0 10 * * 4`) · `/ui/search` · `/ui/media` · A/B.
- MCP: **47 أداة محلية** منها `crm_contacts_digest` / `crm_contact_timeline` / `crm_contact_update` / `crm_customer_stats` لمكتب العملاء، و`content_gaps` و`semantic_search` (BM25 + تجذيع عربي).
- **edge-mcp** منشور على Cloudflare: `https://edge-mcp.fixed-friend.workers.dev` — 3 أدوات
  (extract/search/status)، مسجّل في PicoClaw كخادم MCP ثانٍ. مُتحقَّق من الجوال عبر الوكيل:
  استخراج example.com (172 حرفًا) + `content_gaps` في نفس الدور.
- **بحث ويب أصلي في PicoClaw**: `tools.web.tavily` مفعّل بمفتاح Tavily (1000 استعلام/شهر)،
  والمزوّد `tavily` بدل `sogou`. مُتحقَّق عبر الوكيل: 3 نتائج حقيقية بروابط في ~25 ثانية.
- PicoClaw: مهارات `content-strategist` و`customer-desk` مثبّتة، وMCP `crm` مسجّل؛
  مكتب العملاء يقرأ ويصنّف ولا يرسل.
- **النشر مرة واحدة**: `drain_outbox` مقفل، و`claim_post` من `scheduled` فقط (v4.25.0).
- **نبرة واتساب**: صيغ `*عريض*` و`- قائمة`، منع Markdown، إيموجي ٠–٢، ومحتوى ٣–٥ أسطر
  بموقف/سؤال ومثال وخطوة (v4.25.0).
- **الواجهة**: نظام «تشغيل هادئ» — Tajawal محلي، حدود 1px، ذهبي واحد، تنقّل سفلي
  على الجوال، ونماذج عمودية (v4.26.0).
- الاقتران: `is_logged_in:true` للرقم `966502369637` — بلا QR بعد نقل `storages/`.
- `doctor.sh`: **22 فحصًا ناجحًا · 0 فشل**.
- الاختبارات: `python3 -m unittest discover -s bridge/tests` → **144 اختبارًا OK** ·
  `scripts/e2e_local.py` → **35/35** (منها رد سريع يصل GOWA وتصنيف عبر MCP).
- CI على GitHub: أخضر.

## الريبو

https://github.com/ncecpmotv-cell/whatsapp-channel-crm — **عام**، فرع `main`.
لا أسرار متعقّبة (فُحصت القيم والأنماط). الـ`var/` و`etc/` مستثناة.

## قرارات لا تُنقض بلا سبب

1. **الجوال هو المصدر الوحيد**؛ السيرفر احتياطي متوقف (`~/crm-node` بـvolumes محفوظة).
2. **حالة واحدة = زر ذهبي واحد**؛ لا مراحل فكرية/مراجعة.
3. **منشور `published` غير قابل للتعديل أو الحذف**؛ الإلغاء قبل النشر.
4. **الحذف مسموح للمسودة والملغى فقط**؛ المجدول يُلغى أولًا.
5. **كل حدث يكتب في الجرس من طبقة البيانات** (`CrmClient.notify`) — لا من معالجات HTTP.
6. **التوثيق عقد**: صفحة لكل ميزة + فهرس + roadmap + `check_docs.py` في CI.
7. **الأسرار لا تُكتب في توثيق أو أمثلة**؛ الأمثلة `<BRIDGE_TOKEN>`.

## مصائد وقعنا فيها (لا تعِدها)

- `Origin: null` من متصفح تليجرام الداخلي → عاملها كغياب ترويسة، وCSRF يحسم.
- `tailscale serve` يحتاج `--statedir` وإلا `no TailscaleVarRoot`.
- قيم `crm.env` تُقرأ عبر `Config`، **لا** `os.environ` (مفاتيح الملف غير مُصدَّرة).
- منفذ MCP داخل الحاوية كان 8086؛ على الجوال 8085 — سطر واحد يُعطّل كل الأدوات بصمت.
- PicoClaw يحمل مسار `/data/workspace` من الحاوية؛ على Termux يجب استبداله.
- وحدة runit بلا `$HOME` تفشل فورًا (`down: 0s`) — اكتب المسارات المطلقة.
- `down` marker قديم يُبقي وحدة ميتة بعد الإقلاع رغم `sv up`.
- `pkill -f "picoclaw"` يقتل جلسة SSH نفسها؛ استخدم PID من `pgrep` أو أنماط مبنية.
- النفق `rtunnel` يسقط أحيانًا (خصوصًا بعد إعادة تشغيل) → `sv up rtunnel`.
- **مثال مختصر في مخطط أداة يُرسل حرفيًا**: `wa_send` كان يعرض `1203630...@newsletter`،
  فأرسله الوكيل كما هو → GOWA `500 invalid JID: unexpected number of dots`. العنوان الحقيقي
  يُعاد الآن من `channel_info`، والحرس في `bridge/jids.py` (v4.23.1). لا تكتب `...` في مثال
  argument أبدًا.
- **`sv status <unit>` عبر SSH غير تفاعلي يفشل** بـ`unable to change to service directory`
  لأن `SVDIR` غير مضبوط. استخدم `SVDIR=$PREFIX/var/service sv status <unit>`.
- **مفتاح الجوال في `authorized_keys` مقيّد بـ `permitlisten`**: 2222 · 2223 · 2224 · 2225 ·
  18081 فقط. طلب أي منفذ آخر (مثل 2226 أو 8095) يرد `remote port forwarding failed` —
  و8095 محجوز أصلًا على السيرفر بوحدة `crm-tunnel`. سجل النفق:
  `$PREFIX/var/log/sv/rtunnel/current`.
- **`/hook/publish` كان يقبل توكن الوكيل** فيتجاوز بوابة «النشر بشري فقط»؛ صار يتطلب
  `BRIDGE_TOKEN` حصرًا، و`_caller` يعامل أي توكن غير معروف كـ«وكيل» لا «بشري» (v4.23.2).
- **قطع قسري يترك منفذ 2225 محجوزًا على السيرفر**: جلسة sshd ميتة تحتفظ بالـremote forward،
  فكل محاولة جديدة تفشل وتبدو كـ`banner exchange timeout`. الحل: `ClientAliveInterval 15` +
  `ClientAliveCountMax 3` في `/etc/ssh/sshd_config.d/10-client-alive.conf`، وقتل جلسة sshd
  العالقة عند اللزوم.
- **GOWA webhook قد يبقى على 8086** في `~/gowa-espo/.env` بينما CRM على 8085؛ كل حدث يفشل
  5 مرات ويُبطئ GOWA. صحّح `WHATSAPP_WEBHOOK` ثم أعد تشغيل gowa قسريًا (proot يتجاهل TERM:
  `sv force-stop gowa` ثم اقتل الابن إن بقي).
- **PicoClaw على أندرويد: ملف `.picoclaw.pid` عالق + Go 1.25 = SIGSYS في `pidfd_open`**،
  فيدخل حلقة انهيار بلا رسالة. احذف الملف في سكربت `run` قبل `exec` (مضاف الآن).

## مفتوح الآن

- **الحالة الحالية:** القناة نظيفة من الاختبارات والرسائل القديمة (كلها revoke)، وفيها
  **منشوران** أنشأتهما أنت، و**مسودتان** للوكيل. `outbox` صفان منتهيان.
- **PicoClaw مستقر** (pid guard في `run`) · `daily-mix` 10:00 مفعّل · `doctor`: 22/0.
- **للحفاظ على البقاء:** Termux يجب أن يبقى حيًا — `termux-wake-lock` موجود في `start.sh`،
  ويُستحسن استثناء Termux من تحسين البطارية في أندرويد.

- **v4.23.1 منشور ومُتحقَّق على الجوال** (`2f1e790` + `d1c4f7a`): 66 صفًا كان يحمل
  `1203630...@newsletter` صُحّح إلى `120363409750144525@newsletter`، والحرس يعمل عبر MCP،
  و`doctor.sh`: 22 ناجح · 0 فشل. لا إرسال أُعيد لأي صف.
- **تنظيف المسودات المكررة: تم** (2026-12-03). حُذفت **15** مسودة مكررة (9 مجموعات، 24 صفًا،
  أُبقي الأحدث في كل عنوان)، بعد نسخة احتياطية مُتحقَّقة:
  `~/crm/var/backups/dedupe-20261203-232741.db` (`integrity ok`، 110 منشورًا). لا مراجع خطط/
  إحصاءات/زوايا لأي صف محذوف. الحالة: **48 مسودة · 4 ملغاة · 43 منشورة**، و`duplicate_groups_after=0`
  بين غير المنشور، و`outbox` بلا معلّق. `doctor.sh`: 22/0.
- **تكرار تاريخي في المنشور**: 18 منشورة منشورة بنفس العنوان («سؤال للجمهور…») — `published`
  غير قابل للحذف/التعديل حسب قرار المشروع؛ يحتاج فحصًا مستقلًا (تكرار إرسال قديم أم أثر مزامنة).
- **تكرار أدوات**: PicoClaw يملك الآن `web_search` أصليًا + `web_fetch`، فـ`edge_search`
  و`edge_web_extract` صارا احتياطًا. القيمة المتبقية للـWorker: Google OAuth مستقبلًا.
  قرار: نُبقيه أو نُلغي تسجيله لتوفير سياق — يُحسم عند إضافة أدوات Google.
- **إشعارات تليجرام**: بانتظار `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` (Termux:API يعمل).
- **طبقة سحابية اختيارية**: القرار موثّق في `docs/CLOUD-PLACEMENT.md` (Cloudflare للبحث/Google/الصوت، Convex مؤجل).
- **فجوة تحليلية**: 40 منشورًا فقط — إشارات التوقيت ضعيفة؛ قلها صراحة في أي خطة.

## التنسيق والقدرات (v4.16.0)

- `crm_orchestrate` نداء واحد يرجع: النية (7 أوضاع) · الأرقام · الزوايا · ترتيب المهارات ·
  الخطوات التالية · الحرّاس · ميزانية الاستدعاءات. محفوظ في `crm_runs`.
- `crm_capabilities` + `/ui/capabilities`: المهارات · سيرفرات MCP · الكرون · الحرّاس · آخر تشغيلات.
- كرون: `orchestrator` يوميًا 07:30 (موجز ٥ أسطر) · `editorial-board` اثنين 10:00.
- MCP: `crm` · `edge` · `cloudflare_docs` · `deepwiki` · `context7` (خمسة، السقف العملي).
- النماذج المجانية وإنضباط التوكنز: `docs/MODELS.md`.

## مهارات الوكيل (27) — v4.15.0

`content-strategist` · `channel-brand` · `editorial-board` · `reply-desk` · `hook-lab` ·
`repurpose` · `publish-runbook` — كلها في `~/pico/skills` و`~/pico/workspace/skills`.
كل مهارة محدودة باستدعاء نموذج واحد (عدا `publish-runbook`: صفر). الأدوات: **40**
(أُضيفت `crm_inbox` و`crm_post_pack`).

## قاعدة التكلفة (ملزمة لكل ميزة قادمة)

لا طبقة مدفوعة. كل ميزة سحابية تُشحن بسقف صارم يرفض الطلب (`413`/`429`/`507`) وعدّاد و`/usage`.
السقوف الحالية: 3 نسخ · 8MB للنسخة · 64MB للمجموع · 40 استدعاء ذكاء يوميًا.
التفاصيل والأسعار وقواعد التصميم: [`COST-GUARDRAILS.md`](COST-GUARDRAILS.md) · الميزة `0021`.

## التوكن المزدوج والاعتماد البشري (v4.2.0)

- `AGENT_TOKEN` في `~/crm/crm.env` هو توكن PicoClaw. `BRIDGE_TOKEN` للمالك/الواجهة.
- الوكيل يستطيع: قراءة، موجز، مسودات. **لا يستطيع**: اعتماد خطة، جدولة، نشر، تغيير حالة إلى scheduled.
- الحرّاس في `mcp.py` (`_human_only`) وليست في التعليمات — 5 اختبارات في `bridge/tests/test_guard.py`.
- كرون PicoClaw: `editorial-board` كل اثنين 10:00 (التالي 2026-11-30). المهارات في
  `~/pico/skills` **و** `~/pico/workspace/skills` (قراءة الوكيل محدودة بالـworkspace).

## الرادار واللوحة (v4.1.0)

- **الرادار:** الحافة تجلب 3–10 مصادر RSS كل 30 دقيقة (كرون، بلا نموذج)؛ الجوال يقيس الجِدّة مقابل
  الأرشيف ويخزّن الزوايا في `crm_angles`. الأدوات: `crm_radar_scan` · `crm_angles` ·
  `crm_angle_use` (مسودة فقط) · `crm_angle_dismiss`.
- **اللوحة:** `/ui` = «لوحة القيادة» وفيها: متوسط المشاهدات · التفاعل · الإيقاع · نمو المشتركين ·
  أفضل الأوقات · فجوات المحتوى · الزوايا · الإخفاقات · المسودات · آخر نسخة · آخر نبضة.
- **القياس الحي:** 36 أداة · مسح 40 عنوانًا → 12 زاوية (أعلى جِدّة 0.988) · استدعاء ذكاء واحد
  للمسح اليدوي فقط · المسح الخلفي كل ساعتين بلا استدعاء.

## الحافة (edge-mcp)

- **الرابط الحي:** `https://edge-mcp.ncecpmo.workers.dev` (الإصدار 0.2.0، حساب `0476abbe…`).
- **يعمل الآن:** `/health` · `/heartbeat` · `/status` · `/ai/transcribe` · `/ai/caption`.
- **مُتحقَّق من الجوال عبر MCP:** تحويل صوت mp3 في 2.9 ثانية · وصف صورة في 3.9 ثانية
  (`{description, hashtags}`) · `crm_edge_status` يعيد `version 0.2.0` و`status 200` ·
  `/status` تعرض «يعمل · قبل 0 دقيقة».
- **معلّق:** `/backup` — إنشاء حاوية R2 يعيد `10042 Please enable R2 through the Cloudflare Dashboard`؛
  الربط معلّق في `wrangler.toml` حتى تُفعَّل R2 من اللوحة، ثم يُزال التعليق ويُنشر.
- **الأسرار:** `EDGE_TOKEN` و`BACKUP_KEY` مضبوطان على الـWorker (المفتاح في `~/.cf.env` على السيرفر، 0600).
- **مصيدة المسارات:** الخدمة تقرأ `~/gowa-espo/.env` لا `~/crm/crm.env`؛ استخدم `scripts/phone-edge-env.sh`.
- **مصيدة الاتصال:** `urllib` بلا User-Agent يأخذ 403 `1010` من Cloudflare.

## الخطوات الثلاث القادمة

| # | الخطوة | القبول |
|---|---|---|
| 1 | ~~`edge-mcp` Worker~~ ✅ الكود جاهز (`edge/`) | يتبقى `wrangler deploy` بحسابك ثم `picoclaw mcp add edge` |
| 2 | Google: `gsheet_append` + `gcal_event` (التوكن في أسرار الـWorker) | خطة أسبوع في شيت + أحداث تقويم |
| 3 | SubTurn: محلّل → استراتيجي → محرّر + `/plan` | خطة + مسودات، والسياق < 8k توكن |

## كيف تبدأ جلسة جديدة

```bash
cd ~/phone-crm && git pull
ssh smartp 'sh ~/start.sh status'     # أو: bash ~/doctor.sh
bash scripts/doctor.sh                 # من الريبو
```

ثم اقرأ: `docs/STATE.md` (هذا الملف) → `skill_view whatsapp-channel-crm` →
`docs/CLOUD-PLACEMENT.md` → `ROADMAP.md`.
