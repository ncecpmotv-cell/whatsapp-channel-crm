# الوصول إلى لوحة CRM — كل المسارات

> مساران فقط، وكلاهما متحقَّق حيًّا. لا تعتمد على تطابق شبكات Tailscale: الجهازان على **tailnetين
> مختلفين** (`tail16a0c8` للجوال، `tail89e761` للسيرفر) وحُسِّن المسار عبر نفق SSH بدلًا من ذلك.

## ١) من الجوال نفسه (الأسرع)

```
http://127.0.0.1:8085/ui
المستخدم: crm
كلمة المرور: BRIDGE_TOKEN
```

أمر واحد ينسخ كلمة المرور ويفتح المتصفح:

```bash
bash ~/open.sh
```

## ٢) من أي جهاز داخل tailnet السيرفر (اللابتوب)

```
https://almahdiya-platform.tail89e761.ts.net:8445/ui
نفس المستخدم وكلمة المرور
```

مسار الطلب:

```
لابتوب → tailscale serve :8445 → 127.0.0.1:8095 على السيرفر
       → ssh -L (systemd: crm-tunnel) → 127.0.0.1:2225 → نفق الجوال rtunnel
       → 127.0.0.1:8085 على الجوال
```

## لماذا نفق لا مشاركة tailnet

- المشاركة بين tailnetين تحتاج جلسة إدارة في المتصفح لكل جهاز، وتنكسر عند تغيّر الملكية.
- النفق مبني على **IP العام** للسيرفر لا على Tailscale، فيصمد عند انقطاع الـtailnet.
- الوحدة `crm-tunnel.service` على السيرفر (نسختها في `scripts/systemd/crm-tunnel.service`):
  `Restart=always`، و`rtunnel` على الجوال: حلقة إعادة اتصال كل ٥ ثوانٍ.

```bash
sudo cp scripts/systemd/crm-tunnel.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now crm-tunnel
sudo tailscale serve --bg --https=8445 http://127.0.0.1:8095
```

## التحقق

```bash
# على السيرفر
sudo systemctl is-active crm-tunnel          # active
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8095/health   # 200
curl -s -o /dev/null -w '%{http_code}\n' -u crm:$TOKEN \
  https://almahdiya-platform.tail89e761.ts.net:8445/ui                  # 200

# على الجوال
bash ~/open.sh
```

## الأمان

- Basic auth على كل مسار، والخدمة **ليست** على Funnel: tailnet فقط.
- لا مفاتيح في هذا الملف؛ `BRIDGE_TOKEN` في `~/crm/crm.env` بصلاحية 600.
- النفق يمرّ على `127.0.0.1` على الطرفين، فلا منفذ مفتوح على الإنترنت.

## الصفحات

`/ui` · `/ui/capabilities` · `/ui/plan` · `/ui/radar` · `/ui/edge` · `/ui/brand` · `/ui/search` · `/ui/media`
