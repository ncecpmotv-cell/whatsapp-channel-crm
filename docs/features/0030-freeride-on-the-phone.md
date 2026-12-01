# 0030 — FreeRide على الجوال: بوابة نماذج داخل proot

- **Status:** shipped and running under runit
- **Owner:** @ncecpmotv-cell
- **Shipped in:** v4.19.0
- **Roadmap:** R-39
- **Files:** `docs/FREERIDE.md`, `scripts/phone-start.sh`

## Why

المالك أراد FreeRide على الجوال لا على السيرفر: بوابة واحدة تتنقّل بين الطبقات المجانية عند نفاد
الحصة أو تعطّل مزوّد.

## How

1. `pip` كان معطوبًا (`pyexpat` مقابل `libexpat` قديم) → `pkg install libexpat` (2.8.2 → 2.11.0).
2. `pydantic-core` لا يُبنى على Android → **Debian داخل proot-distro** وفيه `pip install
   freeride-gateway`.
3. المفاتيح داخل rootfs: `…/debian/rootfs/root/.freeride/.env` (0600)، والتليمتري مطفأ.
4. وحدة runit في `$PREFIX/var/service/freeride` تشغّل
   `proot-distro login debian -- freeride serve --port 11343`.
5. PicoClaw: `picoclaw model add -b http://127.0.0.1:11343/v1 -k any -n freeride --model gemma4:31b`،
   والترتيب: `freeride` → `default` (Ollama مباشر) → `fallback` (OpenRouter مباشر).
6. `modelwatch` يفحص البوابة كل ٣٠ دقيقة بلا توكنات ويحوّل عند سقوطها.

## Verify

```
sv status freeride        → run
GET :11343/v1/models      → 200 (18 model with two keys)
gemma4:31b tool call      → crm_inbox · 1.2s
agent turn                → 7.5s، رد عربي سليم
RSS                       → 68 MB · متاح 918 MB
```

## Limits

- OpenRouter المجاني يبرد بعد ~50 طلبًا يوميًا (503 ثم cooling) والبوابة تحوّل إلى Ollama.
- تثبيت نموذج من مزوّد مبرّد = 503؛ لا مكافئ تلقائي عند التثبيت.
- proot يضيف زمنًا وطبقة إشراف؛ `sv status` هو الفحص الأول.
- البوابة طرف ثالث يرى النصوص: لا بيانات عملاء عبرها.

## Links

- `docs/FREERIDE.md`
- [0029 — model failover](0029-model-failover.md)
