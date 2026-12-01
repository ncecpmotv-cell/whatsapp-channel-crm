# 0032 — صفحة الإعدادات: تبديل النموذج بضغطة

- **Status:** shipped
- **Shipped in:** v4.21.0
- **Roadmap:** R-41
- **Files:** `bridge/settings.py`, `bridge/ui.py`, `bridge/app.py`, `bridge/tests/test_settings.py`

## Why

التبديل بين `freeride` (بوابة محلية متعددة المزوّدين) و`default` (Direct عبر Ollama Cloud) كان يحتاج
شلًّا: `picoclaw model <name>`. المالك أراد صفحة إعدادات داخل CRM.

## How

1. **`bridge/settings.py`** يقرأ `model_list` من `~/pico/config.json` ويحوّل الأسماء الداخلية إلى
   تسميات مفهومة: `freeride → FreeRide`، `default → Direct`، `fallback → احتياطي`، مع المنفذ/المضيف
   والمعرّف لكل خيار.
2. **التبديل يمرّ على نفس CLI الوكيل** (`picoclaw model <name>`) ثم يعيد تشغيل وحدة `picoclaw`
   عبر `sv restart` حتى يلتقط التشغيل الجاري الافتراضي الجديد؛ وإن غاب `sv` (بيئة تطوير) يفشل بهدوء.
3. **التحقق بعد الكتابة**: تُقرأ `agents.defaults.model_name` مرة أخرى، والنجاح يعني أنها تساوي المطلوب
   — لا يكفي أن يعيد CLI صفرًا.
4. **الأسماء غير المعروفة تُرفض قبل أي تنفيذ** (لا استدعاء CLI، لا إعادة تشغيل).
5. **فحص اتصال مستقل** (`GET /models` بمهلة ٢.٥ ثانية لكل خيار) يُخزَّن في `meta.model_probe` ويظهر
   في الصفحة؛ الفحص بلا توكنات.
6. الصفحة في `/ui/settings` وتُفتح من ترس ⚙ في الرأس، وتُشعر المالك عبر `notify()` عند التبديل.

## Verify

```
GET  /ui/settings            → 200 وفيه FreeRide وDirect
POST /ui/settings/switch     → الافتراضي يتغيّر، والوحدة تعيد التشغيل، والبطاقة تُظهر النشط
POST /ui/settings/probe      → ٣ صفوف سليم/متعطل بلا استهلاك توكنات
```

اختبارات: `test_settings.py` (٥ اختبارات) + `e2e_local.py` يتحقق من رسم الصفحة (22/22).

## Limits

- التبديل يعيد تشغيل PicoClaw: الجلسة الجارية تنقطع لثوانٍ (المحتوى المنشور لا يتأثر).
- لا يوجد تبديل تلقائي من الصفحة؛ `modelwatch` هو من يحوّل عند الفشل المتكرر، والصفحة تعرض حالته.
- لا أداة MCP للتبديل عن قصد: الوكيل الذي يعيد تشغيل نفسه منتصف الدور يفقد الرد.
- FreeRide يرى النصوص المارّة عبره؛ Direct لا يمرّ ببوابة.

## Links

- [0031 — الوصول من أي جهاز](0031-remote-access-tunnel.md)
- [0029 — model failover](0029-model-failover.md)
