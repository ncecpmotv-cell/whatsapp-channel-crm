# 0038 — نبرة واتساب: صيغ المنصة ومحتوى أقل أكاديمية

- **Status:** code-complete — بانتظار النشر على الجوال
- **Roadmap:** R-47
- **Files:** `bridge/crm.py`, `bridge/mcp.py`, `picoclaw/workspace/AGENTS.md`,
  `picoclaw/workspace/SOUL.md`, `picoclaw/workspace/USER.md`,
  `picoclaw/skills/daily-mix/SKILL.md`,
  `picoclaw/skills/editorial-board/SKILL.md`, `picoclaw/skills/content-strategist/SKILL.md`,
  `bridge/tests/test_content_style.py`

## Why

نصوص القناة كانت تُكتب كتقارير: تعريفات، مصطلحات، فقرات طويلة، وافتتاحيات مثل
«يشهد القطاع…». وواتساب لا يفهم Markdown: `**نص**` و`## عنوان` و`[نص](رابط)` تصل
حرفيًا أو تُفسَّر خطأً. النتيجة منشورات تبدو أكاديمية، وتفاعلها أقل من المحتوى العملي
القصير.

## How

1. **صيغ واتساب الرسمية** — `*عريض*` · `_مائل_` · `~يتوسطه خط~` · ثلاثة backticks
   للأحادي · `-` أو `*` للقائمة · `1.` للترقيم · `>` للاقتباس. الرابط كاملًا في سطر
   مستقل. ممنوع `**` و`#` و`[نص](رابط)` والجداول.
2. **نبرة محادثة** — ٣–٥ أسطر، ٤٠–٩٠ كلمة، فكرة واحدة. افتتاح بموقف أو سؤال، مثال
   ملموس، ثم خطوة أو سؤال. ٦٠٪ موقف عملي · ٢٥٪ رأي/خطأ شائع · ١٥٪ خبر بتأثيره.
3. **إيموجي محدود** — ٠–٢ في المنشور كله، إذا أضاف معنى؛ لا إيموجي في العنوان ولا
   سطر إيموجي كامل.
4. **الفحص** — `crm_lint_post` يرفض `markdown_bold` و`markdown_heading` و`markdown_link`،
   ويحذّر من الجداول وزيادة الإيموجي والافتتاح الأكاديمي. و`_publish` يعيد الفحص قبل أي
   نداء إلى GOWA، فأي خطأ يوقف النشر ويُعلّم المنشور `failed` بدل وصول Markdown للقناة.
   النبرة تُحقن أيضًا في `AGENTS.md` و`SOUL.md` ومهارات PicoClaw و`brand.tone`.

## Verify

```
python3 -m unittest bridge.tests.test_content_style -v
  → 6 tests … OK  (صيغ واتساب، Markdown مرفوض، إيموجي، افتتاح أكاديمي)

python3 -m unittest discover -s bridge/tests
  → Ran 144 tests … OK
```

## Limits

- الفحص يلتقط الشكل لا الذوق؛ «مثال ملموس» و«فكرة واحدة» يقيّمهما المالك.
- لا يحوّل Markdown تلقائيًا؛ يرفضه ويطلب صيغة واتساب، حتى لا يُعاد كتابة نص بالخطأ.
- الإيموجي والتفاعل يختلفان بحسب الجمهور؛ تُقاس النتيجة بـ`content_insights` بعد أسبوع.
