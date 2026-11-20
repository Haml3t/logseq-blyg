# Runbook: a blyg on powerfantasy.xyz/blyg/ (Blygger Studio on Cloudflare)

Hermes, 2026-11-19, task 46475. Sources: blygger.org/start [1], the Blygger Studio README [2], its
`wrangler.jsonc` template [3], the 0.11 upgrade guide's path-mount section [4], and Studio's router
`src/index.ts` [5]. Checked live today: powerfantasy.xyz uses Cloudflare nameservers (alexa/yew) and has
no A record on the apex yet. Latest Studio release: **v0.63.0** (0.64.0 is being prepared on main).

## Summary
- Blygger Studio is one Cloudflare Worker with a D1 database (`DB`) and an R2 bucket (`MEDIA`). Public pages are
  at `/blyg/`, the editor at `/blyg/studio`, and the owner API at `/blyg/api` [2][5].
- `npm run init` only sets up the subdomain shape (`blyg.powerfantasy.xyz`) [3]. For the path `/blyg/`, use the
  **Worker download** install and edit `wrangler.jsonc` by hand. That needs no source build [2].
- The path mount needs two Worker routes (`powerfantasy.xyz/blyg` and `powerfantasy.xyz/blyg/*`). Plain routes
  don't create DNS, so the apex also needs a proxied placeholder record [3].
- Nothing else is served on powerfantasy.xyz, so Studio's paths can't collide with an existing site (the
  collision upstream warns about [1]).
- Time: about 30-45 minutes if R2 is already enabled on the account.

## What it needs from Cloudflare
- **Account features:** Workers (the free plan is fine to start), D1, and R2. R2 has to be switched on once in
  the dashboard, and Cloudflare asks for a payment method even for the free tier.
- **If you deploy yourself:** your normal login through `npx wrangler@4 login` (browser OAuth). No token.
- **If Hermes deploys:** one custom API token, limited to this account and this zone, expiring after the
  hackathon:
  - Account > **Workers Scripts: Edit** (upload the Worker, set secrets, cron triggers)
  - Account > **D1: Edit** (create the database, apply migrations)
  - Account > **Workers R2 Storage: Edit** (create the media bucket)
  - Account > **Account Settings: Read** (lets wrangler find the account id)
  - Zone powerfantasy.xyz > **Workers Routes: Edit** (the two /blyg routes)
  - Zone powerfantasy.xyz > **DNS: Edit** (the apex placeholder record)
  - Zone powerfantasy.xyz > **Zone: Read**
  - Not needed: SSL, page rules, cache settings, other zones, billing, member management.

## Step 1. Cloudflare dashboard (you, about 5 minutes)
1. Go to dash.cloudflare.com and sign in. Pick the account that holds powerfantasy.xyz.
2. In the left sidebar, open **R2 Object Storage**. If it shows a "Purchase R2 / Enable" screen, click through
   it (the free tier covers 10 GB). Add a card if it asks.
3. Open **Websites > powerfantasy.xyz > SSL/TLS > Overview** and check the mode is **Full** or **Full (strict)**.
   Studio refuses `/studio` and `/api` over plain HTTP [5].
4. **DNS > Records** (updated 2026-11-20). The zone holds 6 leftover devops-course records; none serve the
   blyg, and the apex has no record (resolves to nothing). The blyg stays at https://powerfantasy.xyz/blyg/.
   a. **Add record**: Type **AAAA**, Name **@**, IPv6 **100::**, **Proxied**, **Save**. Required: the Worker
      routes (/blyg, /blyg/*) only fire on a proxied hostname.
   b. **Delete** the `vprofile` CNAME: its Elastic Beanstalk target no longer exists (NXDOMAIN), which is a
      subdomain-takeover risk.
   c. **Delete** the four `kubevpro` NS records, and the matching Route 53 hosted zone in AWS (still live,
      $0.50/month), unless still in use.
   d. `www` CNAME (DNS only -> apex): optional, did nothing. www.powerfantasy.xyz/blyg will not work either way.

## Step 2a. If Hermes deploys: make the token (you, about 3 minutes)
1. Top right, click the profile icon, then **My Profile > API Tokens > Create Token**.
2. Under **Custom token**, click **Get started**. Name: `hermes-blyg-powerfantasy`.
3. Add the seven permission rows listed under "What it needs from Cloudflare" above (use **+ Add more** for each row).
4. **Account Resources:** Include > your account. **Zone Resources:** Include > Specific zone > powerfantasy.xyz.
5. **TTL:** end date Nov 28, 2026. Click **Continue to summary**, then **Create Token**.
6. Don't paste the token into Telegram or Logseq. Put it on hermesbot instead:
   `ssh root@hermesbot`, then append `CLOUDFLARE_API_TOKEN=...` to `~/.hermes/.env` with an editor.
   Tell Hermes "token is in". Hermes then runs Step 2b with the token and checks with you before the final
   `wrangler deploy`.

## Step 2b. Deploy (on the desktop, or Hermes with the token)
Needs Node 22 or newer (`node -v`).
1. Download `blygger-worker-0.63.0.tar.gz` and `SHA256SUMS` from
   github.com/blygger/blygger-studio/releases/tag/v0.63.0, then:
   ```
   sha256sum -c SHA256SUMS --ignore-missing
   tar -xzf blygger-worker-0.63.0.tar.gz && cd blygger-worker-0.63.0
   npx wrangler@4 login          # skip when CLOUDFLARE_API_TOKEN is set
   npx wrangler@4 whoami         # note the account id
   npx wrangler@4 d1 create blyg-powerfantasy            # note database_id
   npx wrangler@4 r2 bucket create blyg-powerfantasy-media
   ```
2. Edit `wrangler.jsonc` in that folder [2][3]:
   - `"name": "blyg-powerfantasy"` and add `"account_id": "<from whoami>"`
   - D1: `"database_name": "blyg-powerfantasy"`, `"database_id": "<from d1 create>"`. Keep `"binding": "DB"`.
   - R2: `"bucket_name": "blyg-powerfantasy-media"`. Keep `"binding": "MEDIA"`.
   - `"vars": { "MOUNT": "/blyg" }`
   - Add the routes (both are needed: Cloudflare's `/*` doesn't match the bare prefix [3]):
     ```
     "routes": [
       { "pattern": "powerfantasy.xyz/blyg", "zone_name": "powerfantasy.xyz" },
       { "pattern": "powerfantasy.xyz/blyg/*", "zone_name": "powerfantasy.xyz" }
     ]
     ```
   - Leave `main: "worker.js"`, `no_bundle: true` and `migrations_dir` as shipped.
3. Database, secrets, deploy [2]:
   ```
   npx wrangler@4 d1 migrations apply DB --remote
   npx wrangler@4 secret put OWNER_PASSWORD     # you type it; use your password manager
   npx wrangler@4 secret put COOKIE_SECRET      # 64 random hex chars, e.g. from: openssl rand -hex 32
   node normalize-import-dates.mjs --remote
   npx wrangler@4 deploy
   ```
   Hermes never sets OWNER_PASSWORD. If Hermes deploys, it stops before this step and you run the
   `secret put OWNER_PASSWORD` line yourself (from any machine logged into wrangler, or the dashboard: Workers &
   Pages > blyg-powerfantasy > Settings > Variables and Secrets > Add > type Secret).

## Step 3. Check it and set it up (you, about 10 minutes)
1. Open `https://powerfantasy.xyz/blyg/blyg.json`: `generator` should say `blygger-studio/0.63.0` (add `?x=1` if
   it's cached) [4].
2. Open `https://powerfantasy.xyz/blyg/studio`, sign in with the owner password.
3. Settings: set the **title** (e.g. "Power Fantasy") and the **author name**. Don't keep a generic default title:
   blygger.org says shared defaults caused impersonation flags on blygger.com [1].
4. Add a few subscriptions (e.g. blygger.org's own blyg, VGR's).
5. Publish a short first fragment, then check it on `https://powerfantasy.xyz/blyg/` and in
   `https://powerfantasy.xyz/blyg/feed.xml`.
6. Back up: Studio > More > download backup (keep a copy after the first post).

## Step 4. At kickoff (Fri Nov 20, 12 PM ET)
- Submit `https://powerfantasy.xyz/blyg/` at blygger.com so readers can find it [1] (that's the existing task
  "add the blyg to blygger.com and share it in the Discord").

## Notes and risks
- **Pre-1.0:** the wire format can change between releases, so upgrading is how the blyg stays readable to others.
  Each changelog entry has a `Migrations:` line; read it before upgrading [1]. To upgrade a download install,
  replace `worker.js` and `migrations/`, run `d1 migrations apply`, then deploy [2].
- **Subdomain alternative:** `blyg.powerfantasy.xyz` is upstream's recommended shape. `npm run init` sets it up
  end to end, with a Custom Domain that creates its own DNS [1][3]. Switch to it if the path routes give trouble.
  The path costs nothing extra today because the apex serves nothing else.
- **The apex** `https://powerfantasy.xyz/` will error until the placeholder landing page task is done. The blyg
  under /blyg/ works regardless.
- **Free-plan limits:** Studio uses 3 cron triggers (every minute, every 15 min, daily) [3]. That fits the free
  plan, but heavy AI use or a big import may need Workers Paid ($5/mo). AI is optional and off until you pick a
  model.

## Sources
- [1] Build a blyg, blygger.org: https://blygger.org/start/
- [2] Blygger Studio README (Installation, Worker download, Upgrading): https://github.com/blygger/blygger-studio
- [3] Blygger Studio wrangler.jsonc template: https://github.com/blygger/blygger-studio/blob/main/wrangler.jsonc
- [4] Upgrading to Blygger Studio 0.11, path-mounted blygs: https://github.com/blygger/blygger-studio/blob/main/docs/upgrading-to-0.11.md
- [5] Blygger Studio router, src/index.ts (mounted /studio and /api, HTTPS check): https://github.com/blygger/blygger-studio/blob/main/src/index.ts
