# SendGrid DNS Setup for bhor.online

These steps are required once so SendGrid can send as omkar@bhor.online.

## 1. Verify Sender (Single Sender Verification)

Go to https://app.sendgrid.com/settings/sender_auth and either:
- **Domain Authentication** (recommended): Add DKIM/SPF records to bhor.online DNS
- **Single Sender**: Just verify omkar@bhor.online (simpler, but lower deliverability)

## 2. Get API Key

1. Go to https://app.sendgrid.com/settings/api_keys
2. Create API key with "Mail Send" permission
3. Set env var: `export SENDGRID_API_KEY="SG.xxxxx"`

## 3. Test

```bash
cd ~/ws/agents/ipo-agent
python -m ipo_scout.main --run-once
```
