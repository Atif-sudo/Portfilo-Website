import hmac
import json
import mimetypes
import os
import re
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import mysql.connector
except ImportError:
    mysql = None

ROOT = Path(__file__).resolve().parent
PORT = int(os.getenv('PORT', '3000'))
DB_PATH = ROOT / 'portfolio.db'

ALLOWED_STATIC_EXTENSIONS = {
    '.html', '.css', '.js', '.jpg', '.jpeg', '.png', '.gif',
    '.svg', '.ico', '.webp', '.woff', '.woff2',
}

MAX_CONTACT_BODY_BYTES = 10_000
EMAIL_PATTERN = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')

RATE_LIMITS = {
    'contact': (60, 5),
    'feedback': (600, 3),
    'visit': (10, 1),
    'admin': (300, 10),
}
_rate_limit_lock = threading.Lock()
_rate_limit_history = {}

MAX_FEEDBACK_BODY_BYTES = 3_000


def is_rate_limited(bucket, client_ip):
    window_seconds, max_requests = RATE_LIMITS[bucket]
    now = time.time()
    key = (bucket, client_ip)
    with _rate_limit_lock:
        history = [t for t in _rate_limit_history.get(key, []) if now - t < window_seconds]
        if len(history) >= max_requests:
            _rate_limit_history[key] = history
            return True
        history.append(now)
        _rate_limit_history[key] = history
        return False


def sanitize_text(value, max_length):
    cleaned = re.sub(r'[\x00-\x1f\x7f<>]', '', str(value or ''))
    return cleaned.strip()[:max_length]


def load_env_file():
    env_path = ROOT / '.env'
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue

        key, value = [part.strip() for part in line.split('=', 1)]
        if key and not os.getenv(key):
            os.environ[key] = value.strip('"').strip("'")


def build_mysql_config():
    if mysql is None:
        return None

    mysql_host = os.getenv('MYSQL_HOST')
    mysql_user = os.getenv('MYSQL_USER')
    mysql_password = os.getenv('MYSQL_PASSWORD')
    mysql_database = os.getenv('MYSQL_DATABASE')
    if not (mysql_host and mysql_user and mysql_password and mysql_database):
        return None

    return {
        'host': mysql_host,
        'port': int(os.getenv('MYSQL_PORT', '3306')),
        'user': mysql_user,
        'password': mysql_password,
        'database': mysql_database,
        'autocommit': True,
        'charset': 'utf8mb4',
        'use_unicode': True,
    }


load_env_file()

ADMIN_TOKEN = (os.getenv('ADMIN_TOKEN') or '').strip()
MYSQL_CONFIG = build_mysql_config()


def init_db():
    if MYSQL_CONFIG is not None:
        try:
            connection = mysql.connector.connect(
                host=MYSQL_CONFIG['host'],
                port=MYSQL_CONFIG['port'],
                user=MYSQL_CONFIG['user'],
                password=MYSQL_CONFIG['password'],
                autocommit=True,
                charset='utf8mb4',
                use_unicode=True,
            )
            cursor = connection.cursor()
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{MYSQL_CONFIG['database']}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            cursor.execute(f"USE `{MYSQL_CONFIG['database']}`")
            cursor.execute(
                '''
                CREATE TABLE IF NOT EXISTS portfolio_messages (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    name VARCHAR(255) NOT NULL,
                    email VARCHAR(255) NOT NULL,
                    message TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                '''
            )
            cursor.execute(
                '''
                CREATE TABLE IF NOT EXISTS site_stats (
                    id INT PRIMARY KEY,
                    visitor_count INT NOT NULL DEFAULT 0
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                '''
            )
            cursor.execute('INSERT IGNORE INTO site_stats (id, visitor_count) VALUES (1, 0)')
            cursor.execute(
                '''
                CREATE TABLE IF NOT EXISTS feedback (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    name VARCHAR(80) NOT NULL,
                    message VARCHAR(300) NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                '''
            )
            connection.close()
            return 'mysql'
        except Exception as exc:
            print(f'MySQL init warning: {exc}. Falling back to SQLite.', file=sys.stderr)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS portfolio_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            '''
        )
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS site_stats (
                id INTEGER PRIMARY KEY,
                visitor_count INTEGER NOT NULL DEFAULT 0
            )
            '''
        )
        conn.execute('INSERT OR IGNORE INTO site_stats (id, visitor_count) VALUES (1, 0)')
        conn.execute(
            '''
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            '''
        )
        conn.commit()
    return 'sqlite'


def save_contact_message(name, email, message):
    if MYSQL_CONFIG is not None:
        try:
            connection = mysql.connector.connect(**MYSQL_CONFIG)
            cursor = connection.cursor()
            cursor.execute(
                'INSERT INTO portfolio_messages (name, email, message) VALUES (%s, %s, %s)',
                (name, email, message),
            )
            connection.commit()
            connection.close()
            return True
        except Exception as exc:
            print(f'MySQL contact insert failed: {exc}. Falling back to SQLite.', file=sys.stderr)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            'INSERT INTO portfolio_messages (name, email, message) VALUES (?, ?, ?)',
            (name, email, message),
        )
        conn.commit()
    return True


def increment_visitor_count():
    if MYSQL_CONFIG is not None:
        try:
            connection = mysql.connector.connect(**MYSQL_CONFIG)
            cursor = connection.cursor()
            cursor.execute('UPDATE site_stats SET visitor_count = visitor_count + 1 WHERE id = 1')
            connection.commit()
            cursor.execute('SELECT visitor_count FROM site_stats WHERE id = 1')
            row = cursor.fetchone()
            connection.close()
            if row is not None:
                return row[0]
        except Exception as exc:
            print(f'MySQL visitor increment failed: {exc}. Falling back to SQLite.', file=sys.stderr)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('UPDATE site_stats SET visitor_count = visitor_count + 1 WHERE id = 1')
        conn.commit()
        row = conn.execute('SELECT visitor_count FROM site_stats WHERE id = 1').fetchone()
    return row[0] if row else 0


def get_visitor_count():
    if MYSQL_CONFIG is not None:
        try:
            connection = mysql.connector.connect(**MYSQL_CONFIG)
            cursor = connection.cursor()
            cursor.execute('SELECT visitor_count FROM site_stats WHERE id = 1')
            row = cursor.fetchone()
            connection.close()
            if row is not None:
                return row[0]
        except Exception as exc:
            print(f'MySQL visitor read failed: {exc}. Falling back to SQLite.', file=sys.stderr)

    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute('SELECT visitor_count FROM site_stats WHERE id = 1').fetchone()
    return row[0] if row else 0


def save_feedback(name, message):
    if MYSQL_CONFIG is not None:
        try:
            connection = mysql.connector.connect(**MYSQL_CONFIG)
            cursor = connection.cursor()
            cursor.execute(
                'INSERT INTO feedback (name, message) VALUES (%s, %s)',
                (name, message),
            )
            connection.commit()
            connection.close()
            return True
        except Exception as exc:
            print(f'MySQL feedback insert failed: {exc}. Falling back to SQLite.', file=sys.stderr)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            'INSERT INTO feedback (name, message) VALUES (?, ?)',
            (name, message),
        )
        conn.commit()
    return True


def get_feedback_list(limit=20):
    if MYSQL_CONFIG is not None:
        try:
            connection = mysql.connector.connect(**MYSQL_CONFIG)
            cursor = connection.cursor()
            cursor.execute(
                'SELECT id, name, message, created_at FROM feedback ORDER BY id DESC LIMIT %s',
                (limit,),
            )
            rows = cursor.fetchall()
            connection.close()
            return [{'id': r[0], 'name': r[1], 'message': r[2], 'createdAt': str(r[3])} for r in rows]
        except Exception as exc:
            print(f'MySQL feedback read failed: {exc}. Falling back to SQLite.', file=sys.stderr)

    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            'SELECT id, name, message, created_at FROM feedback ORDER BY id DESC LIMIT ?',
            (limit,),
        ).fetchall()
    return [{'id': r[0], 'name': r[1], 'message': r[2], 'createdAt': str(r[3])} for r in rows]


def delete_feedback(feedback_id):
    if MYSQL_CONFIG is not None:
        try:
            connection = mysql.connector.connect(**MYSQL_CONFIG)
            cursor = connection.cursor()
            cursor.execute('DELETE FROM feedback WHERE id = %s', (feedback_id,))
            deleted = cursor.rowcount > 0
            connection.commit()
            connection.close()
            return deleted
        except Exception as exc:
            print(f'MySQL feedback delete failed: {exc}. Falling back to SQLite.', file=sys.stderr)

    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.execute('DELETE FROM feedback WHERE id = ?', (feedback_id,))
        conn.commit()
        return cursor.rowcount > 0


class PortfolioHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _client_ip(self):
        forwarded = self.headers.get('X-Forwarded-For')
        if forwarded:
            return forwarded.split(',')[0].strip()
        return self.client_address[0]

    def _is_admin_authorized(self):
        # Fail closed: if no ADMIN_TOKEN is configured, admin actions are disabled entirely.
        if not ADMIN_TOKEN:
            return False

        auth_header = self.headers.get('Authorization', '')
        if not auth_header.startswith('Bearer '):
            return False

        supplied = auth_header[len('Bearer '):].strip()
        return hmac.compare_digest(supplied, ADMIN_TOKEN)

    def do_GET(self):
        if self.path == '/api/health':
            self._send_json({'status': 'ok', 'database': DB_STATUS})
            return

        if self.path == '/api/visitors':
            self._send_json({'count': get_visitor_count()})
            return

        if self.path == '/api/feedback':
            self._send_json({'items': get_feedback_list()})
            return

        file_path = self._resolve_path(self.path)
        if file_path is None:
            self._send_error(404, 'Not found')
            return

        self._serve_file(file_path)

    def do_POST(self):
        if self.path == '/api/contact':
            self._handle_contact_submission()
            return

        if self.path == '/api/visitors':
            self._handle_visitor_increment()
            return

        if self.path == '/api/feedback':
            self._handle_feedback_submission()
            return

    def do_DELETE(self):
        if self.path.startswith('/api/feedback/'):
            self._handle_feedback_delete()
            return

        self._send_error(404, 'Not found')

        self._send_error(404, 'Not found')

    def _handle_contact_submission(self):
        if is_rate_limited('contact', self._client_ip()):
            self._send_json({'error': 'Too many requests. Please try again shortly.'}, status=429)
            return

        try:
            content_length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            content_length = 0

        if content_length <= 0 or content_length > MAX_CONTACT_BODY_BYTES:
            self._send_error(413, 'Payload too large.')
            return

        raw_body = self.rfile.read(content_length)

        try:
            payload = json.loads(raw_body.decode('utf-8') or '{}')
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json({'error': 'Invalid JSON payload.'}, status=400)
            return

        if not isinstance(payload, dict):
            self._send_json({'error': 'Invalid JSON payload.'}, status=400)
            return

        # Honeypot: real visitors never fill this hidden field, only bots do.
        # Pretend success without saving anything, so bots don't learn they were caught.
        if str(payload.get('website', '')).strip():
            self._send_json({
                'success': True,
                'message': 'Thanks! Your message has been saved and I will get back to you soon.'
            })
            return

        name = sanitize_text(payload.get('name', ''), 80)
        email = sanitize_text(payload.get('email', ''), 120)
        message = sanitize_text(payload.get('message', ''), 1200)

        if not name or not email or not message:
            self._send_json({'error': 'Name, email, and message are required.'}, status=400)
            return

        if not EMAIL_PATTERN.match(email):
            self._send_json({'error': 'Please provide a valid email address.'}, status=400)
            return

        save_contact_message(name, email, message)
        self._send_json({
            'success': True,
            'message': 'Thanks! Your message has been saved and I will get back to you soon.'
        })

    def _handle_visitor_increment(self):
        if is_rate_limited('visit', self._client_ip()):
            self._send_json({'count': get_visitor_count()})
            return

        self._send_json({'count': increment_visitor_count()})

    def _handle_feedback_submission(self):
        if is_rate_limited('feedback', self._client_ip()):
            self._send_json({'error': 'Too many submissions. Please try again later.'}, status=429)
            return

        try:
            content_length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            content_length = 0

        if content_length <= 0 or content_length > MAX_FEEDBACK_BODY_BYTES:
            self._send_error(413, 'Payload too large.')
            return

        raw_body = self.rfile.read(content_length)

        try:
            payload = json.loads(raw_body.decode('utf-8') or '{}')
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json({'error': 'Invalid JSON payload.'}, status=400)
            return

        if not isinstance(payload, dict):
            self._send_json({'error': 'Invalid JSON payload.'}, status=400)
            return

        # Honeypot: same pattern as the contact form.
        if str(payload.get('website', '')).strip():
            self._send_json({'success': True})
            return

        name = sanitize_text(payload.get('name', ''), 60)
        message = sanitize_text(payload.get('message', ''), 280)

        if not name or not message:
            self._send_json({'error': 'Name and feedback message are required.'}, status=400)
            return

        if len(message) < 5:
            self._send_json({'error': 'Please write a bit more feedback.'}, status=400)
            return

        save_feedback(name, message)
        self._send_json({'success': True, 'items': get_feedback_list()})

    def _handle_feedback_delete(self):
        if is_rate_limited('admin', self._client_ip()):
            self._send_json({'error': 'Too many requests.'}, status=429)
            return

        if not self._is_admin_authorized():
            self._send_json({'error': 'Unauthorized.'}, status=401)
            return

        id_part = self.path.split('/api/feedback/', 1)[1].split('?', 1)[0]
        if not id_part.isdigit():
            self._send_json({'error': 'Invalid feedback id.'}, status=400)
            return

        deleted = delete_feedback(int(id_part))
        if not deleted:
            self._send_json({'error': 'Feedback entry not found.'}, status=404)
            return

        self._send_json({'success': True, 'items': get_feedback_list()})

    def _resolve_path(self, raw_path):
        path = raw_path.split('?', 1)[0]
        if path in ('', '/'):
            return ROOT / 'index.html'

        safe_path = path.lstrip('/')
        if safe_path.startswith('api/'):
            return None

        if any(part.startswith('.') for part in safe_path.split('/')):
            return None

        requested = (ROOT / safe_path).resolve()
        if ROOT not in requested.parents and requested != ROOT:
            return None

        if requested.suffix.lower() not in ALLOWED_STATIC_EXTENSIONS:
            return None

        if requested.exists() and requested.is_file():
            return requested

        return None

    def _send_security_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        self.send_header('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        self.send_header('Strict-Transport-Security', 'max-age=63072000; includeSubDomains')
        self.send_header(
            'Content-Security-Policy',
            "default-src 'self'; img-src 'self' https://fonts.gstatic.com https://images.unsplash.com data:; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.tailwindcss.com https://unpkg.com "
            "https://cdnjs.cloudflare.com https://fonts.googleapis.com; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; connect-src 'self'; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none';"
        )

    def _serve_file(self, file_path):
        mime_type, _ = mimetypes.guess_type(str(file_path))
        if mime_type is None:
            mime_type = 'application/octet-stream'

        try:
            content = file_path.read_bytes()
        except OSError:
            self._send_error(404, 'File not found')
            return

        self.send_response(200)
        self.send_header('Content-Type', mime_type)
        self.send_header('Content-Length', str(len(content)))
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, status, message):
        self.send_response(status)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(message.encode('utf-8'))


DB_STATUS = init_db()

if __name__ == '__main__':
    server = ThreadingHTTPServer(('0.0.0.0', PORT), PortfolioHandler)
    print(f'Portfolio AI server running at http://localhost:{PORT}')
    print(f'Database status: {DB_STATUS}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nShutting down server...')
        server.server_close()
        sys.exit(0)
