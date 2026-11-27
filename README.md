# Mohammed Atif Ansari — Cyber Security Portfolio

**Live site:** [https://atif-ansari.onrender.com](https://atif-ansari.onrender.com)

A cybersecurity analyst portfolio covering Breach and Attack Simulation (BAS), Attack Surface Management (ASM), and Continuous Automated Red Teaming (CART), with a premium React-based frontend and a database-ready backend.

## Features
- React UI (precompiled to plain JS, no in-browser Babel) covering About, Skills, Tools & Platforms, Security Work, Certifications, Experience, Education, Feedback, and Contact
- Original terminal-themed animations: cyber boot-sequence preloader, canvas matrix-rain, typing terminal readout, and a dot-matrix "Site Directory" reveal
- A live visitor counter and a public Visitor Feedback wall (posts to the page instantly), both backed by the database
- Password-protected admin mode (`?admin=1`) to delete feedback entries — visitors never see any admin controls
- Python backend exposing `/api/health`, `/api/contact`, `/api/visitors`, and `/api/feedback`
- MySQL-ready persistence with SQLite fallback for local development
- Deployable to [Render](https://render.com) via the included `render.yaml`

## Local setup
1. Copy `.env.example` to `.env`.
2. Generate an admin token and set it as `ADMIN_TOKEN` in `.env`:
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`
   (leave it blank to disable admin actions entirely)
3. Set MySQL values if you want to use MySQL instead of the SQLite fallback.
4. Start the app:

   python server.py

Then open http://localhost:3000

## MySQL setup
A schema file is included at `database/mysql_schema.sql`.

Run:

```sql
CREATE DATABASE IF NOT EXISTS portfolio_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE portfolio_db;
CREATE TABLE IF NOT EXISTS portfolio_messages (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  email VARCHAR(255) NOT NULL,
  message TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

Then set your `.env` values to match your MySQL instance.

## Deployment
The repo includes `render.yaml` for one-click deployment to [Render](https://render.com):
1. Sign in to Render with GitHub.
2. New + → Blueprint → select this repo.
3. Render detects `render.yaml` and deploys a free web service running `python server.py`.
4. In the service's Environment settings, add `ADMIN_TOKEN` with your own secret value (same command as above) so you can delete feedback entries in production. Never commit this value — it only goes in Render's dashboard and your local `.env`.

## Admin mode
Visit the site with `?admin=1` appended to the URL (e.g. `https://your-site.onrender.com/?admin=1`) and enter your `ADMIN_TOKEN` when prompted to reveal delete buttons on feedback entries. Regular visitors never see this UI, and the server rejects any delete request without the correct token.

## Notes
- The server will use MySQL automatically when valid configuration is present.
- If MySQL is not reachable, it falls back to the local SQLite database so the site keeps working.
- On Render's free tier, the service sleeps after 15 minutes of inactivity (first request after that takes ~30-50s to wake up), and the SQLite database resets on each redeploy.
