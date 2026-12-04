# 0037 — نشر واحد فقط: قفل الطابور ومنع إعادة حجز المنشور

- **Status:** code-complete — بانتظار النشر على الجوال
- **Roadmap:** R-46
- **Files:** `bridge/service.py`, `bridge/crm.py`, `bridge/tests/test_bridge.py`,
  `bridge/tests/test_crm.py`

## Why

سجل الإنتاج أظهر نفس المنشور يُرسل مرتين بفارق ٠٫٣–٠٫٦ ثانية:

```
10:38:45 published af3806c7dcfd
10:38:46 published af3806c7dcfd
10:40:16 published 207c97733e69
10:40:17 published 207c97733e69
```

السبب مكوّنان اجتمعا:

1. `drain_outbox()` كان يُستدعى من ثلاث جهات في نفس العملية: زر النشر في الواجهة،
   مؤقّت الـoutbox كل ١٠ ثوانٍ، ومزامنة المنشورات المستحقة. لا قفل بينها، فيمكن أن
   يقرأ اثنان نفس صف الـoutbox قبل أن يعلّمه أيٌّ منهما.
2. `claim_post()` كان يقبل الانتقال من `publishing` إلى `publishing`، فالثاني يظن أنه
   حجز المنشور بينما الأول يرسله بالفعل. `enqueue()` يمنع صفين، لكنه لا يمنع معالجين
   لنفس الصف.

## How

1. **قفل واحد للطابور** — `Bridge._drain_lock` يلفّ `drain_outbox()` بالكامل؛ أي نداء
   ثانٍ ينتظر بدل أن يقرأ نفس الصف.
2. **حجز ذرّي حقيقي** — `claim_post()` يقبل `status='scheduled'` فقط. منشور بحالة
   `publishing` لا يمكن حجزه مرة ثانية.
3. **اختبار انحدار** — خيطان يستدعيان `drain_outbox()` على نفس المنشور، مع بوابة بطيئة
   (٢٠٠ms) لتوسيع نافذة التسابق؛ النتيجة: إرسال واحد وحالة `published`.

## Verify

```
python3 -m unittest bridge.tests.test_bridge -v
  → test_two_concurrent_drains_publish_exactly_once … ok

python3 -m unittest discover -s bridge/tests
  → Ran 144 tests … OK
```

بعد النشر على الجوال: راقب سجل `grep "published"`؛ يجب ألا يظهر نفس المعرّف مرتين.

## Limits

- القفل داخل عملية واحدة. لو شُغّلت نسختان من CRM على نفس قاعدة البيانات، يلزم حجز
  صف الـoutbox على مستوى SQLite (`status='running'` + `RETURNING`).
- إن انهارت العملية أثناء `publishing` يبقى المنشور معلّقًا؛ لا يُعاد تلقائيًا حفاظًا
  على «مرة واحدة» — يراجعه المالك من الواجهة.
