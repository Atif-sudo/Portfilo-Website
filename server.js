require('dotenv').config();

const express = require('express');
const path = require('path');

const app = express();
const PORT = process.env.PORT || 3000;
const requestTimestamps = new Map();
const contactMessages = [];

function sanitizeText(value, maxLength = 2000) {
  return String(value ?? '')
    .replace(/[\u0000-\u001F\u007F]/g, '')
    .replace(/[<>]/g, '')
    .trim()
    .slice(0, maxLength);
}

function isEmailValid(email) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(email || '').trim());
}

const ALLOWED_STATIC_EXTENSIONS = new Set([
  '.html', '.css', '.js', '.jpg', '.jpeg', '.png', '.gif',
  '.svg', '.ico', '.webp', '.woff', '.woff2'
]);

function enforceRateLimit(ip, limitPerMinute = 20) {
  const now = Date.now();
  const windowMs = 60 * 1000;
  const history = requestTimestamps.get(ip) || [];
  const recent = history.filter((timestamp) => now - timestamp < windowMs);

  if (recent.length >= limitPerMinute) {
    return false;
  }

  recent.push(now);
  requestTimestamps.set(ip, recent);
  return true;
}

app.disable('x-powered-by');
app.set('trust proxy', 1);
app.use((req, res, next) => {
  res.setHeader('X-Frame-Options', 'DENY');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Referrer-Policy', 'strict-origin-when-cross-origin');
  res.setHeader('Permissions-Policy', 'camera=(), microphone=(), geolocation=()');
  res.setHeader(
    'Content-Security-Policy',
    "default-src 'self'; img-src 'self' https://fonts.gstatic.com data:; script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.tailwindcss.com https://unpkg.com https://cdnjs.cloudflare.com https://fonts.googleapis.com; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none';"
  );
  next();
});
app.use(express.json({ limit: '1mb' }));
app.use(express.urlencoded({ extended: true, limit: '1mb' }));

app.post('/api/contact', (req, res) => {
  const clientIp = req.ip || req.socket.remoteAddress || 'unknown';
  if (!enforceRateLimit(clientIp, 10)) {
    return res.status(429).json({ error: 'Too many contact attempts. Please try again later.' });
  }

  const honeypot = sanitizeText(req.body?.website || '', 200);
  if (honeypot) {
    return res.status(200).json({
      message: 'Your inquiry has been received successfully. I will get back to you soon.'
    });
  }

  const name = sanitizeText(req.body?.name || '', 80);
  const email = sanitizeText(req.body?.email || '', 120);
  const message = sanitizeText(req.body?.message || '', 1200);

  if (!name || !email || !message) {
    return res.status(400).json({ error: 'Name, email, and message are required.' });
  }

  if (!isEmailValid(email)) {
    return res.status(400).json({ error: 'Please provide a valid email address.' });
  }

  contactMessages.push({
    name,
    email,
    message,
    createdAt: new Date().toISOString(),
    clientIp
  });

  return res.status(200).json({
    message: 'Your inquiry has been received successfully. I will get back to you soon.'
  });
});

app.use((req, res, next) => {
  if (req.method !== 'GET' && req.method !== 'HEAD') return next();
  if (req.path.startsWith('/api/') || req.path === '/') return next();
  const ext = path.extname(req.path).toLowerCase();
  if (!ALLOWED_STATIC_EXTENSIONS.has(ext)) {
    return res.status(404).json({ error: 'Not found.' });
  }
  return next();
});

app.use(express.static(path.join(__dirname), { dotfiles: 'deny' }));

app.get('*', (req, res) => {
  if (req.path.startsWith('/api/')) {
    return res.status(404).json({ error: 'Not found.' });
  }

  return res.sendFile(path.join(__dirname, 'index.html'));
});

app.listen(PORT, () => {
  console.log(`Portfolio AI server running at http://localhost:${PORT}`);
});
