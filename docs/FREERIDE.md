# FreeRide على الجوال — التركيب العامل والقياس

> رُكِّب فعليًا على الجوال ويعمل الآن كطبقة الفشل التلقائي بين المزوّدين المجانيين.
> كل رقم أدناه مقاس على الجهاز، لا منقول.

## ما هو

**FreeRideV3** بوابة محلية متوافقة مع OpenAI على `127.0.0.1:11343` توزّع الطلب على طبقات مجانية
(OpenRouter · Ollama Cloud · Gemini · Groq · NVIDIA…) مع فشل تلقائي ودوران عند نفاد الحصة.
(v1 إضافة لـOpenClaw ولا تصلح لـPicoClaw.)

## لماذا proot وليس pip مباشرة

1. `pip` كان معطوبًا على Termux:
   `ImportError: cannot locate symbol "XML_GetCurrentLineNumber64"` — أُصلح بترقية `libexpat`
   من 2.8.2 إلى **2.11.0**: `pkg install libexpat` (حزمة واحدة، لا ترقية نظام كاملة).
2. بعد الإصلاح فشل بناء `pydantic-core` (maturin/Rust على Android) — لا wheel متوافق.
3. الحل: **Debian داخل proot-distro** حيث توجد wheels manylinux جاهزة.

## التركيب العامل (كما هو على الجهاز)

```bash
pkg install -y libexpat
proot-distro install debian
proot-distro login debian -- bash -c "
  apt-get update -qq &&
  DEBIAN_FRONTEND=noninteractive apt-get install -y python3-pip &&
  pip install --break-system-packages freeride-gateway"
proot-distro login debian -- freeride telemetry off
```

المفاتيح **داخل** الـrootfs (لا في Termux، ولا في المستودع):

```
…/containers/debian/rootfs/root/.freeride/.env     (0600)
  OPENROUTER_API_KEY=…
  OLLAMA_CLOUD_API_KEY=…
```

## التشغيل تحت runit

`runsvdir` على هذا الجهاز يراقب `$PREFIX/var/service` (لا `~/.termux/service`):

```sh
# $PREFIX/var/service/freeride/run
exec proot-distro login debian -- freeride serve --port 11343 2>&1
# $PREFIX/var/service/freeride/log/run
exec svlogd -tt /data/data/com.termux/files/usr/var/service/freeride/log
```

`sv up freeride` · `sv status freeride` · السجل `…/freeride/log/current`.
أُضيف إلى `~/start.sh` وإلى `scripts/phone-start.sh` (تشغيل وإيقاف).

## الربط بـPicoClaw

```bash
picoclaw model add -b http://127.0.0.1:11343/v1 -k any -n freeride --model gemma4:31b
```

الترتيب في `~/pico/config.json` (الأول = المفضّل، و`modelwatch` يفحصه):

| # | الاسم | النموذج | الدور |
|---|---|---|---|
| 0 | `freeride` | `gemma4:31b` عبر البوابة | الأساسي — فشل تلقائي بين المزوّدين |
| 1 | `default` | `deepseek-v4.1-flash` مباشر | بديل إن سقطت البوابة |
| 2 | `fallback` | `baidu/ernie-5.5:free` | بديل ثالث |

## القياس

```
كتالوج البوابة       → 18 نموذجًا بمفتاحين (6 نماذج Ollama عند تبريد OpenRouter)
gemma4:31b بأداة     → tool_calls صحيح · 1.2s
دور وكيل كامل        → 7.5s · أداة crm_inbox + رد عربي سليم
ذاكرة مكدّس FreeRide → 68 MB
متاح على الجوال      → 918 MB من 2691
```

## حدود صادقة

- **OpenRouter المجاني يبرد** بعد ~50 طلبًا يوميًا: يظهر `503` ثم `keys cooling`؛ البوابة تحوّل إلى
  Ollama ويتقلّص الكتالوج تلقائيًا.
- **pinning**: تثبيت نموذج من مزوّد مبرّد يعيد 503 مباشرة؛ اختر نموذجًا من مزوّد متاح.
- **proot طبقة إضافية**: زمن أول طلب أبطأ، والمراقبة عبر `sv status freeride`.
- **البوابة ترى النصوص**: هي طرف ثالث في مسار المحتوى — لا تُرسل بيانات عملاء إلى أي مزوّد.
- التليمتري يجب أن يبقى مطفأً، والمفاتيح لا تخرج من الجهاز.
