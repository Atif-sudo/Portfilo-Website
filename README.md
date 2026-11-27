# Mohammed Atif Ansari — Cyber Security Portfolio

**Live site:** [https://atif-ansari.onrender.com](https://atif-ansari.onrender.com)

A cybersecurity analyst portfolio covering Breach and Attack Simulation (BAS), Attack Surface Management (ASM), and Continuous Automated Red Teaming (CART), with a premium React-based frontend and a database-ready backend.

## Features
- React UI (precompiled to plain JS, no in-browser Babel) covering About, Skills, Tools & Platforms, Security Work, Certifications, Experience, and Contact
- Original terminal-themed animations: cyber boot-sequence preloader, canvas matrix-rain, typing terminal readout, and a dot-matrix "Site Directory" reveal
- Python backend exposing `/api/health` and `/api/contact`
- MySQL-ready contact persistence with SQLite fallback for local development
- Deployable to [Render](https://render.com) via the included `render.yaml`

## Local setup
1. Copy `.env.example` to `.env`.
2. Set MySQL values if you want to use MySQL instead of the SQLite fallback.
3. Start the app:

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

## Notes
- The server will use MySQL automatically when valid configuration is present.
- If MySQL is not reachable, it falls back to the local SQLite database so the site keeps working.
- On Render's free tier, the service sleeps after 15 minutes of inactivity (first request after that takes ~30-50s to wake up), and the SQLite database resets on each redeploy.
