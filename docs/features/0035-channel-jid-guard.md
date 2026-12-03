# 0035 — حرس عنوان القناة: لا JID مختصر إلى GOWA

- **Status:** code-complete — بانتظار النشر على الجوال
- **Roadmap:** R-44
- **Files:** `bridge/jids.py`, `bridge/mcp.py`, `bridge/service.py`, `bridge/crm.py`,
  `bridge/tests/test_jids.py`

## Why

نداء `wa_send` بعنوان `1203630...@newsletter` — وهو **مثال مختصر** مكتوب في وصف الأداة نفسها —
وصل حرفيًا إلى GOWA، فردّ `500 invalid JID: unexpected number of dots in JID`. لا أداة كانت
تعيد للوكيل عنوان القناة الحقيقي، فنسخ المثال. والأسوأ: الجسر صنّف خطأ الإدخال كخطأ شبكة،
فاستهلك محاولات الإعادة الخمس وبقي المنشور «مجدولًا» بلا سبب مفهوم.

## How

1. **`bridge/jids.py`** — `normalize_channel_jid` يقبل `<أرقام>@newsletter` فقط ويرفض النقاط
   والنقاط الثلاثية والترميز العلمي (`1.2e+17`). لا «يُصلح» قيمة مشوّهة: حذف النقاط من رقم
   عائم ينتج قناة مختلفة، وقناة خاطئة أسوأ من رفض واضح. `normalize_recipient` يتحقق من أرقام
   الهاتف ويمرّر JID المحادثات/المجموعات.
2. **حدود MCP** — `wa_send`, `crm_create_channel_post`, `crm_approve_plan`,
   `wa_channel_messages` كلها تمرّ عبر المدقّق. رسالة الرفض **تسمّي عنوان القناة المضبوط**،
   فيصحّح الوكيل نفسه في النداء التالي بدل التخمين.
3. **الاكتشاف بدل التخمين** — `channel_info` يعيد `jid` الصريح (وكان يستعلم عمودًا غير موجود
   `jid` بدل `channel_jid` فيعيد `profile: null` دائمًا). و`crm_create_channel_post` صار
   `channelJid` اختياريًا ويهبط على القناة المضبوطة.
4. **التصنيف** — `create_channel_post` يرفض العنوان وقت الإنشاء، و`_publish` يرفض أي صف قديم
   تالف ويسجّله `failed` برسالة عربية قبل أي نداء شبكة. وأخطاء GOWA من نوع `invalid JID`
   و`479` صارت دائمة، فلا تستهلك محاولات الإعادة.
5. **وصف الأدوات** — حُذفت الأمثلة المختصرة من مخططات MCP واستُبدلت بصيغة صريحة
   («أرقام فقط، استدعِ `channel_info`»)، لأن النموذج يقرأ المثال كبيانات.

## Verify

```
python3 -m unittest discover -s bridge/tests
  → Ran 126 tests … OK   (منها 8 جديدة: jids + الحرس + التصنيف)

python3 -c "from jids import normalize_channel_jid as n; n('1203630...@newsletter')"
  → InvalidJid: … the channel number must be digits only — dots/ellipsis are not part of a channel JID

wa_send(to="1203630...@newsletter")
  → isError=true، والرسالة تحوي 120363409750144525@newsletter، ولا نداء إلى GOWA

صف قديم بعنوان تالف → drain_outbox
  → status=failed، last_error فيه «عنوان القناة غير صالح»، pending_count=0
```

## Limits

- **لا يصلح عنوانًا مشوّهًا** ولا يخمّن القناة من رقم عائم؛ يرفض ويطلب العنوان الصحيح.
- لا يتحقق من وجود القناة أو صلاحية النشر — هذا يبقى حكم GOWA/واتساب.
- أرقام الاختبار القصيرة (`1203630@newsletter`) تمرّ من حيث الشكل؛ الطول الواقعي يتحقق منه
  واتساب عند الإرسال.
