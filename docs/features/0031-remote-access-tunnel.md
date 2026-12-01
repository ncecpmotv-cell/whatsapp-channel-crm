# 0031 — الوصول من أي جهاز: نفق بدل دمج شبكات Tailscale

- **Status:** shipped
- **Shipped in:** v4.20.0
- **Roadmap:** R-40
- **Files:** `docs/ACCESS.md`, `/etc/systemd/system/crm-tunnel.service` (على السيرفر)

## Why

الجوال على tailnet `tail16a0c8` والسيرفر على `tail89e761`؛ فـ`smartp.tail16a0c8.ts.net` لا يُحلّ من
السيرفر ولا من اللابتوب. الوصول كان ممكنًا من الجوال فقط عبر `127.0.0.1`.

## How

1. **لا مشاركة tailnet ولا إعادة تسجيل**: كلاهما يحتاج جلسة إدارة ويُعاد عند تغيّر الملكية، ويضعف
   مقاومة الانقطاع.
2. على السيرفر: `crm-tunnel.service` يشغّل
   `ssh -N -T -L 127.0.0.1:8095:127.0.0.1:8085 smartp` مع `Restart=always`.
   `smartp` في `~/.ssh/config` = `127.0.0.1:2225` (نفق `rtunnel` على الجوال، مبني على IP العام).
3. على السيرفر: `tailscale serve --bg --https=8445 http://127.0.0.1:8095` — HTTPS داخل الـtailnet فقط.
4. نفق عكسي من الجوال جُرِّب أولًا (`-R`) ورفضه sshd بـ`remote port forwarding failed` مهما كان المنفذ؛
   فأُلغي (`crmfwd` حُذفت) وبقي الاتجاه من السيرفر إلى الجوال.

## Verify

```
sudo systemctl is-active crm-tunnel        → active
curl 127.0.0.1:8095/health                 → 200
curl -u crm:$TOKEN :8445/ui                → 200
/ui/capabilities                           → freeride · gemma4:31b · سليم
```

## Limits

- يعتمد على `rtunnel` على الجوال؛ عند سقوطه يتوقف المسار البعيد (المسار المحلي يبقى).
- السيرفر نفسه على tailnet مختلف عن الجوال: لا تشارك الملفات بينهما عبر Tailscale، بل عبر النفق.
- Basic auth فقط؛ لا تُفتح على Funnel ولا على شبكة عامة.

## Links

- `docs/ACCESS.md`
- [0030](0030-freeride-on-the-phone.md)
