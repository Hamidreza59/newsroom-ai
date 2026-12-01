# Production deployment files

`compose.prod.yml` runs the site on the EC2 instance from [`infra/`](../infra/README.md): `web`, `api`, `mcp` and `cloudflared` on one private Docker network. No port is published on the host; all traffic arrives through the Cloudflare Tunnel.

The instance fetches this file from `s3://<bucket>/deploy/compose.prod.yml`, which the `deploy` GitHub workflow uploads on every deploy. `ECR_REGISTRY` and `IMAGE_TAG` are set by the instance; `CLOUDFLARE_TUNNEL_TOKEN` comes from the SSM parameter `/newsroom/env`. Optionally add `CLOUDFLARED_TAG` there to pin the cloudflared image.

Check locally:

```bash
ECR_REGISTRY=123456789012.dkr.ecr.us-east-1.amazonaws.com CLOUDFLARE_TUNNEL_TOKEN=x \
  docker compose -f deploy/compose.prod.yml config
```

## Cloudflare setup (manual, one time)

1. **Add the site.** In Cloudflare, Add a site, `aeqora.ai`, Free plan. Cloudflare imports the existing DNS records from Porkbun.
2. **Check the email records survived.** Compare against Porkbun's DNS page before switching nameservers: the Zoho `MX` records (`mx.zoho.com`, `mx2.zoho.com`, `mx3.zoho.com`), the SPF `TXT` (`v=spf1 include:zoho.com ...`), the DKIM `TXT` (`<selector>._domainkey`), the DMARC `TXT` (`_dmarc`), and any `zoho-verification` or other verification records. Add any that are missing, and keep all mail records **DNS only** (grey cloud).
3. **Change nameservers** at Porkbun to the two Cloudflare nameservers shown. Propagation can take minutes to hours; Cloudflare emails when the site is active.
4. **Create the tunnel.** Zero Trust, Networks, Tunnels, Create a tunnel, Cloudflared, name it `newsroom`. Copy the tunnel token (the long string after `--token`). Do not install a connector locally.
5. **Store the token:**
   ```bash
   aws ssm put-parameter --profile newsroom --region us-east-1 --name /newsroom/env \
     --type SecureString --overwrite --value "$(printf 'CLOUDFLARE_TUNNEL_TOKEN=%s\n' '<token>')"
   ```
6. **Add public hostnames** on the tunnel:

   | Hostname | Service |
   |---|---|
   | `aeqora.ai` | `HTTP`, `web:3000` |
   | `api.aeqora.ai` | `HTTP`, `api:8000` |

   Cloudflare creates the proxied CNAME records; delete any old `A` or `CNAME` for those names if it complains.
7. **SSL/TLS mode.** Set to **Full**. The tunnel encrypts traffic to Cloudflare and the origin hop is local HTTP, so no origin certificate is needed. Turn on Always Use HTTPS.
8. **Cache rules.** Caching, Cache Rules: when URI path starts with `/_next/static/`, Eligible for cache, Edge TTL 1 month (the files are content-hashed). Leave `api.aeqora.ai` uncached unless you add short TTLs deliberately.
9. **Check.** After the first deploy, `https://aeqora.ai` and `https://api.aeqora.ai/api/health` should respond, and the tunnel shows Healthy in Zero Trust.
