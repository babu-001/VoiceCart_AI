"""SQLite source of truth for 150+ products, carts, orders, preferences, and encrypted delivery profiles."""
from __future__ import annotations

import json
import secrets
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet

from app.admin_auth import create_password_hash, verify_password
from app.catalog_seed import CATALOG_PRODUCTS
from app.config import settings
from app.models import CartItem, CartSummary, DeliveryInfo, OrderRecord, Product
from app.services.checkout_service import delivery_field_issue


def _get_cipher(db_path: Path) -> Fernet:
    if settings.VOICECART_ENCRYPTION_KEY:
        return Fernet(settings.VOICECART_ENCRYPTION_KEY.encode("utf-8"))
    key_file = db_path.parent / ".voicecart_dev.key"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        key = key_file.read_bytes().strip()
    else:
        key = Fernet.generate_key()
        key_file.write_bytes(key)
    return Fernet(key)


class Database:
    """SQLite manager for products, carts, orders, preferences, and encrypted delivery profiles."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = Path(db_path or settings.DATABASE_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._cipher = _get_cipher(self.db_path)
        self._init_schema()
        self._sync_configured_admin()
        self._seed_products()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS preferences (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    language TEXT NOT NULL DEFAULT 'en-IN',
                    speech_rate REAL NOT NULL DEFAULT 1.0
                );

                INSERT OR IGNORE INTO preferences (id, language, speech_rate)
                VALUES (1, 'en-IN', 1.0);

                CREATE TABLE IF NOT EXISTS saved_delivery_profiles (
                    profile_id TEXT PRIMARY KEY,
                    encrypted_payload BLOB NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    password_hash TEXT NOT NULL,
                    full_name TEXT NOT NULL DEFAULT '',
                    email TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS user_sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS admins (
                    id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    email TEXT COLLATE NOCASE,
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS auth_sessions (
                    session_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('user', 'admin')),
                    expires_at INTEGER NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS auth_rate_limits (
                    action TEXT NOT NULL,
                    client_key TEXT NOT NULL,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    window_started_at INTEGER NOT NULL,
                    blocked_until INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (action, client_key)
                );

                CREATE TABLE IF NOT EXISTS products (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    brand TEXT NOT NULL,
                    description TEXT NOT NULL,
                    price REAL NOT NULL,
                    stock INTEGER NOT NULL DEFAULT 0,
                    rating REAL NOT NULL DEFAULT 4.3,
                    review_count INTEGER NOT NULL DEFAULT 0,
                    is_featured INTEGER NOT NULL DEFAULT 0,
                    is_bestseller INTEGER NOT NULL DEFAULT 0,
                    image_url TEXT NOT NULL,
                    specs_json TEXT NOT NULL DEFAULT '{}',
                    is_managed INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS cart_items (
                    session_id TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    quantity INTEGER NOT NULL DEFAULT 1,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (session_id, product_id),
                    FOREIGN KEY (product_id) REFERENCES products(id)
                );

                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    customer_name TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    delivery_address TEXT NOT NULL,
                    delivery_info_json TEXT,
                    items_json TEXT NOT NULL,
                    subtotal REAL NOT NULL,
                    total REAL NOT NULL,
                    payment_method TEXT NOT NULL DEFAULT 'Not recorded',
                    status TEXT NOT NULL DEFAULT 'Simulated Order Placed',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            if "full_name" not in user_cols:
                conn.execute("ALTER TABLE users ADD COLUMN full_name TEXT NOT NULL DEFAULT ''")
            if "email" not in user_cols:
                conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_unique
                ON users(email COLLATE NOCASE)
                WHERE email IS NOT NULL AND email <> ''
                """
            )
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_admins_email_unique
                ON admins(email COLLATE NOCASE)
                WHERE email IS NOT NULL AND email <> ''
                """
            )
            # Migrate older voicecart.db schema if columns are missing
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(products)").fetchall()}
            migrations = {
                "rating": "ALTER TABLE products ADD COLUMN rating REAL NOT NULL DEFAULT 4.3",
                "review_count": "ALTER TABLE products ADD COLUMN review_count INTEGER NOT NULL DEFAULT 0",
                "is_featured": "ALTER TABLE products ADD COLUMN is_featured INTEGER NOT NULL DEFAULT 0",
                "is_bestseller": "ALTER TABLE products ADD COLUMN is_bestseller INTEGER NOT NULL DEFAULT 0",
                "is_managed": "ALTER TABLE products ADD COLUMN is_managed INTEGER NOT NULL DEFAULT 0",
            }
            for col, ddl in migrations.items():
                if col not in cols:
                    conn.execute(ddl)
            order_cols = {r["name"] for r in conn.execute("PRAGMA table_info(orders)").fetchall()}
            if "payment_method" not in order_cols:
                conn.execute(
                    "ALTER TABLE orders ADD COLUMN payment_method TEXT NOT NULL DEFAULT 'Not recorded'"
                )
            if "delivery_info_json" not in order_cols:
                conn.execute("ALTER TABLE orders ADD COLUMN delivery_info_json TEXT")

    def _sync_configured_admin(self) -> None:
        email = settings.ADMIN_EMAIL.strip().lower()
        password = settings.ADMIN_PASSWORD
        credentials_configured = bool(email and len(email) <= 254 and 12 <= len(password) <= 1024)
        with self._connect() as conn:
            current = None
            if credentials_configured:
                current = conn.execute(
                    """
                    SELECT id, password_hash FROM admins
                    WHERE email = ? COLLATE NOCASE
                    """,
                    (email,),
                ).fetchone()

            if current and verify_password(password, current["password_hash"]):
                conn.execute(
                    "DELETE FROM auth_sessions WHERE role = 'admin' AND account_id <> ?",
                    (current["id"],),
                )
                conn.execute("DELETE FROM admins WHERE id <> ?", (current["id"],))
                conn.execute(
                    """
                    UPDATE admins SET full_name = 'Administrator', username = ?
                    WHERE id = ?
                    """,
                    (email, current["id"]),
                )
                return

            conn.execute("DELETE FROM auth_sessions WHERE role = 'admin'")
            conn.execute("DELETE FROM admins")
            if credentials_configured:
                conn.execute(
                    """
                    INSERT INTO admins (id, full_name, email, username, password_hash)
                    VALUES (?, 'Administrator', ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        email,
                        email,
                        create_password_hash(password),
                    ),
                )

    def create_user_account(
        self, full_name: str, email: str, password_hash: str
    ) -> dict[str, str]:
        user_id = str(uuid.uuid4())
        username = f"user-{uuid.uuid4().hex}"
        normalized_email = email.strip().lower()
        with self._connect() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO users (id, username, password_hash, full_name, email)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (user_id, username, password_hash, full_name.strip(), normalized_email),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("An account with this email address already exists.") from exc
        return {
            "id": user_id,
            "username": username,
            "full_name": full_name.strip(),
            "email": normalized_email,
        }

    def get_user_by_identity(self, identity: str) -> Optional[dict[str, str]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, username, password_hash, full_name, email
                FROM users
                WHERE email = ? COLLATE NOCASE OR username = ? COLLATE NOCASE
                """,
                (identity.strip(), identity.strip()),
            ).fetchone()
            return dict(row) if row else None

    def update_user_password_hash(self, user_id: str, password_hash: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (password_hash, user_id),
            )

    def get_admin_by_identity(self, identity: str) -> Optional[dict[str, str]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, full_name, email, username, password_hash
                FROM admins
                WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE
                """,
                (identity.strip(), identity.strip()),
            ).fetchone()
            return dict(row) if row else None

    def get_admin_by_id(self, admin_id: str) -> Optional[dict[str, str]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, full_name, email, username FROM admins WHERE id = ?",
                (admin_id,),
            ).fetchone()
            return dict(row) if row else None

    def create_auth_session(self, account_id: str, role: str, expires_at: int) -> str:
        session_id = secrets.token_urlsafe(32)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO auth_sessions (session_id, account_id, role, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, account_id, role, expires_at),
            )
        return session_id

    def auth_session_is_active(
        self, session_id: str, account_id: str, role: str
    ) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM auth_sessions
                WHERE session_id = ? AND account_id = ? AND role = ? AND expires_at > ?
                """,
                (session_id, account_id, role, int(time.time())),
            ).fetchone()
            return row is not None

    def revoke_auth_session(self, session_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE session_id = ?", (session_id,))

    def auth_rate_limit_remaining(self, action: str, client_key: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT blocked_until FROM auth_rate_limits
                WHERE action = ? AND client_key = ?
                """,
                (action, client_key),
            ).fetchone()
            return max(0, int(row["blocked_until"]) - int(time.time())) if row else 0

    def record_auth_failure(
        self, action: str, client_key: str, max_attempts: int, window_seconds: int
    ) -> None:
        now = int(time.time())
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT attempt_count, window_started_at
                FROM auth_rate_limits WHERE action = ? AND client_key = ?
                """,
                (action, client_key),
            ).fetchone()
            if not row or now - int(row["window_started_at"]) >= window_seconds:
                attempt_count = 1
                window_started_at = now
            else:
                attempt_count = int(row["attempt_count"]) + 1
                window_started_at = int(row["window_started_at"])
            blocked_until = now + window_seconds if attempt_count >= max_attempts else 0
            conn.execute(
                """
                INSERT INTO auth_rate_limits (
                    action, client_key, attempt_count, window_started_at, blocked_until
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(action, client_key) DO UPDATE SET
                    attempt_count = excluded.attempt_count,
                    window_started_at = excluded.window_started_at,
                    blocked_until = excluded.blocked_until
                """,
                (action, client_key, attempt_count, window_started_at, blocked_until),
            )

    def clear_auth_rate_limit(self, action: str, client_key: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM auth_rate_limits WHERE action = ? AND client_key = ?",
                (action, client_key),
            )

    def create_user(self, username: str, password_hash: str) -> dict[str, str]:
        user_id = str(uuid.uuid4())
        with self._connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)",
                    (user_id, username.strip(), password_hash),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("An account with this username already exists.") from exc
        return {"id": user_id, "username": username.strip()}

    def get_user_by_username(self, username: str) -> Optional[dict[str, str]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash FROM users WHERE username = ? COLLATE NOCASE",
                (username.strip(),),
            ).fetchone()
            return dict(row) if row else None

    @staticmethod
    def _session_has_data(conn: sqlite3.Connection, session_id: str) -> bool:
        return bool(
            conn.execute(
                """
                SELECT 1 FROM cart_items WHERE session_id = ?
                UNION ALL
                SELECT 1 FROM orders WHERE session_id = ?
                UNION ALL
                SELECT 1 FROM saved_delivery_profiles WHERE profile_id = ?
                LIMIT 1
                """,
                (session_id, session_id, session_id),
            ).fetchone()
        )

    def claim_user_session(self, session_id: str, user_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT user_id FROM user_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if row:
                return row["user_id"] == user_id
            if self._session_has_data(conn, session_id):
                return False
            conn.execute(
                "INSERT OR IGNORE INTO user_sessions (session_id, user_id) VALUES (?, ?)",
                (session_id, user_id),
            )
            owner = conn.execute(
                "SELECT user_id FROM user_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            return bool(owner and owner["user_id"] == user_id)

    def user_owns_session(self, session_id: str, user_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT user_id FROM user_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            return bool(row and row["user_id"] == user_id)

    def get_session_owner(self, session_id: str) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT user_id FROM user_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            return row["user_id"] if row else None

    def _seed_products(self) -> None:
        with self._connect() as conn:
            catalog_ids = {item["id"] for item in CATALOG_PRODUCTS}
            existing_ids = {
                r["id"]
                for r in conn.execute("SELECT id FROM products WHERE is_managed = 0").fetchall()
            }
            # Remove legacy pre-150 seed IDs only if not referenced in cart/orders
            legacy_ids = existing_ids - catalog_ids
            if legacy_ids:
                referenced = {
                    r[0] for r in conn.execute("SELECT DISTINCT product_id FROM cart_items").fetchall()
                }
                for lid in legacy_ids - referenced:
                    conn.execute("DELETE FROM products WHERE id = ?", (lid,))

            for item in CATALOG_PRODUCTS:
                description = item["description"].strip() or (
                    f"{item['name']} is a {item['category']} product priced at "
                    f"₹{item['price']:,.0f}. Key features include "
                    f"{', '.join(f'{key}: {value}' for key, value in item['specs'].items())}."
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO products (
                        id, name, category, brand, description, price, stock,
                        rating, review_count, is_featured, is_bestseller, image_url, specs_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["id"],
                        item["name"],
                        item["category"],
                        item["brand"],
                        description,
                        item["price"],
                        item["stock"],
                        item["rating"],
                        item["review_count"],
                        item["is_featured"],
                        item["is_bestseller"],
                        item["image_url"],
                        json.dumps(item["specs"]),
                    ),
                )
                conn.execute(
                    "UPDATE products SET description = ? WHERE id = ? AND TRIM(description) = ''",
                    (description, item["id"]),
                )

    @staticmethod
    def _row_to_product(row: sqlite3.Row) -> Product:
        return Product(
            id=row["id"],
            name=row["name"],
            category=row["category"],
            brand=row["brand"],
            description=row["description"],
            price=float(row["price"]),
            stock=int(row["stock"]),
            rating=float(row["rating"]),
            review_count=int(row["review_count"]),
            is_featured=bool(row["is_featured"]),
            is_bestseller=bool(row["is_bestseller"]),
            image_url=row["image_url"],
            specs=json.loads(row["specs_json"] or "{}"),
        )

    # --- Preferences ---
    def get_preferences(self) -> dict:
        with self._connect() as conn:
            row = conn.execute("SELECT language, speech_rate FROM preferences WHERE id = 1").fetchone()
            return dict(row) if row else {"language": "en-IN", "speech_rate": 1.0}

    def update_preferences(
        self,
        language: Optional[str] = None,
        speech_rate: Optional[float] = None,
    ) -> dict:
        current = self.get_preferences()
        new_lang = language or current["language"]
        new_rate = speech_rate if speech_rate is not None else current["speech_rate"]
        with self._connect() as conn:
            conn.execute(
                "UPDATE preferences SET language = ?, speech_rate = ? WHERE id = 1",
                (new_lang, new_rate),
            )
        return self.get_preferences()

    # --- Delivery Profiles ---
    def save_delivery_profile(self, profile_id: str, info: DeliveryInfo) -> None:
        payload = json.dumps(info.model_dump()).encode("utf-8")
        encrypted = self._cipher.encrypt(payload)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO saved_delivery_profiles (profile_id, encrypted_payload, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(profile_id) DO UPDATE SET
                    encrypted_payload = excluded.encrypted_payload,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (profile_id, encrypted),
            )

    def load_delivery_profile(self, profile_id: str) -> Optional[DeliveryInfo]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT encrypted_payload FROM saved_delivery_profiles WHERE profile_id = ?",
                (profile_id,),
            ).fetchone()
            if not row:
                return None
            raw = self._cipher.decrypt(row["encrypted_payload"])
            return DeliveryInfo(**json.loads(raw.decode("utf-8")))

    # --- Products ---
    def _build_product_where(
        self,
        query: Optional[str] = None,
        category: Optional[str] = None,
        brand: Optional[str] = None,
        max_price: Optional[float] = None,
    ) -> tuple[str, list]:
        where = "WHERE 1=1"
        params: list = []

        if category and category.lower() != "all":
            where += " AND LOWER(category) = LOWER(?)"
            params.append(category.strip())
        if brand and brand.lower() != "all":
            where += " AND LOWER(brand) = LOWER(?)"
            params.append(brand.strip())
        if max_price is not None:
            where += " AND price <= ?"
            params.append(float(max_price))
        if query:
            import re
            cleaned_q = re.sub(r"[^\w\s]", " ", query.lower())
            tokens = [t.strip() for t in cleaned_q.split() if len(t.strip()) > 1]
            stop = {
                "mobile", "phone", "phones", "mobiles", "under", "below",
                "show", "me", "search", "find", "buy", "and", "the", "for",
            }
            meaningful = [t for t in tokens if t not in stop]
            for tok in meaningful:
                where += " AND (LOWER(name) LIKE ? OR LOWER(brand) LIKE ? OR LOWER(category) LIKE ? OR LOWER(description) LIKE ?)"
                like = f"%{tok}%"
                params.extend([like, like, like, like])
        return where, params

    def count_products(
        self,
        query: Optional[str] = None,
        category: Optional[str] = None,
        brand: Optional[str] = None,
        max_price: Optional[float] = None,
    ) -> int:
        if query and query.strip():
            return len(self._search_fuzzy_products(query, category, brand, max_price))
        where, params = self._build_product_where(category=category, brand=brand, max_price=max_price)
        with self._connect() as conn:
            return int(conn.execute(f"SELECT COUNT(*) FROM products {where}", params).fetchone()[0])

    def search_products(
        self,
        query: Optional[str] = None,
        category: Optional[str] = None,
        brand: Optional[str] = None,
        max_price: Optional[float] = None,
        sort: str = "popularity",
        limit: int = 24,
        offset: int = 0,
    ) -> list[Product]:
        if query and query.strip():
            matches = self._search_fuzzy_products(query, category, brand, max_price)
            if sort == "price_asc":
                matches.sort(key=lambda product: (product.price, -product.review_count))
            elif sort == "price_desc":
                matches.sort(key=lambda product: (-product.price, -product.review_count))
            elif sort == "rating":
                matches.sort(key=lambda product: (-product.rating, -product.review_count))
            elif sort != "popularity":
                matches.sort(key=lambda product: (-product.review_count, -product.rating))
            return matches[offset : offset + limit]

        where, params = self._build_product_where(category=category, brand=brand, max_price=max_price)
        order_map = {
            "price_asc": "ORDER BY price ASC, review_count DESC",
            "price_desc": "ORDER BY price DESC, review_count DESC",
            "rating": "ORDER BY rating DESC, review_count DESC",
            "popularity": "ORDER BY review_count DESC, rating DESC",
        }
        order_sql = order_map.get(sort, order_map["popularity"])
        sql = f"SELECT * FROM products {where} {order_sql} LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_product(r) for r in rows]

    @staticmethod
    def _normalize_search_text(value: str) -> list[str]:
        import re

        normalized = value.lower().replace("&", " and ")
        normalized = re.sub(r"\b(?:i want to|i need to|i want|please|search for|search|find|show me|show|buy)\b", " ", normalized)
        normalized = re.sub(r"[^a-z0-9]+", " ", normalized)
        stop_words = {"a", "an", "and", "for", "me", "of", "the", "to", "product"}
        aliases = {
            "mobile": "smartphone",
            "mobiles": "smartphone",
            "phone": "smartphone",
            "phones": "smartphone",
            "laptop": "laptop",
            "mackbook": "macbook",
        }
        return [
            aliases.get(word, word)
            for word in normalized.split()
            if word not in stop_words and len(word) > 1
        ]

    def _search_fuzzy_products(
        self,
        query: str,
        category: Optional[str],
        brand: Optional[str],
        max_price: Optional[float],
    ) -> list[Product]:
        from difflib import SequenceMatcher

        query_tokens = self._normalize_search_text(query)
        if not query_tokens:
            return []

        where, params = self._build_product_where(category=category, brand=brand, max_price=max_price)
        with self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM products {where}", params).fetchall()

        matches: list[tuple[float, Product]] = []
        compact_query = "".join(query_tokens)
        for row in rows:
            product = self._row_to_product(row)
            searchable = " ".join(
                [
                    product.name,
                    product.brand,
                    product.category,
                    product.description,
                    *product.specs.keys(),
                    *product.specs.values(),
                ]
            )
            product_tokens = self._normalize_search_text(searchable)
            term_scores = []
            for token in query_tokens:
                best = 0.0
                for candidate in product_tokens:
                    if token == candidate or token in candidate:
                        score = 1.0
                    else:
                        score = SequenceMatcher(None, token, candidate).ratio()
                    best = max(best, score)
                term_scores.append(best)
            average = sum(term_scores) / len(term_scores)
            compact_name = "".join(self._normalize_search_text(product.name))
            compact_score = SequenceMatcher(None, compact_query, compact_name).ratio()
            score = average * 0.82 + compact_score * 0.18
            if min(term_scores) >= 0.55 and score >= 0.64:
                matches.append((score, product))

        matches.sort(key=lambda pair: pair[0], reverse=True)
        return [product for _, product in matches]

    def get_featured_products(self, limit: int = 6) -> list[Product]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM products WHERE is_featured = 1 ORDER BY rating DESC, review_count DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_product(r) for r in rows]

    def get_bestseller_products(self, limit: int = 6) -> list[Product]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM products WHERE is_bestseller = 1 ORDER BY review_count DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_product(r) for r in rows]

    def get_brands(self, category: Optional[str] = None) -> list[str]:
        with self._connect() as conn:
            if category and category.lower() != "all":
                rows = conn.execute(
                    "SELECT DISTINCT brand FROM products WHERE LOWER(category) = LOWER(?) ORDER BY brand ASC",
                    (category,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT DISTINCT brand FROM products ORDER BY brand ASC").fetchall()
            return [r["brand"] for r in rows]

    def get_product(self, product_id: str) -> Optional[Product]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
            return self._row_to_product(row) if row else None

    @staticmethod
    def _ensure_unique_product(
        conn: sqlite3.Connection, name: str, brand: str, exclude_id: Optional[str] = None
    ) -> None:
        sql = "SELECT id FROM products WHERE LOWER(name) = LOWER(?) AND LOWER(brand) = LOWER(?)"
        params: list[str] = [name.strip(), brand.strip()]
        if exclude_id:
            sql += " AND id != ?"
            params.append(exclude_id)
        if conn.execute(sql, params).fetchone():
            raise ValueError("A product with this name and brand already exists.")

    def add_product(self, product_data: dict) -> Product:
        product_id = f"admin-{uuid.uuid4().hex}"
        with self._connect() as conn:
            self._ensure_unique_product(conn, product_data["name"], product_data["brand"])
            conn.execute(
                """
                INSERT INTO products (
                    id, name, category, brand, description, price, stock,
                    rating, review_count, is_featured, is_bestseller, image_url,
                    specs_json, is_managed
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 4.3, 0, 0, 0, ?, '{}', 1)
                """,
                (
                    product_id,
                    product_data["name"],
                    product_data["category"],
                    product_data["brand"],
                    product_data["description"],
                    product_data["price"],
                    product_data["stock"],
                    product_data["image_url"],
                ),
            )
        product = self.get_product(product_id)
        if not product:
            raise RuntimeError("The saved product could not be loaded.")
        return product

    def update_product(self, product_id: str, product_data: dict) -> Product:
        with self._connect() as conn:
            if not conn.execute("SELECT 1 FROM products WHERE id = ?", (product_id,)).fetchone():
                raise KeyError("Product not found.")
            self._ensure_unique_product(
                conn, product_data["name"], product_data["brand"], exclude_id=product_id
            )
            conn.execute(
                """
                UPDATE products
                SET name = ?, category = ?, brand = ?, description = ?, price = ?, stock = ?,
                    image_url = ?
                WHERE id = ?
                """,
                (
                    product_data["name"],
                    product_data["category"],
                    product_data["brand"],
                    product_data["description"],
                    product_data["price"],
                    product_data["stock"],
                    product_data["image_url"],
                    product_id,
                ),
            )
        product = self.get_product(product_id)
        if not product:
            raise RuntimeError("The updated product could not be loaded.")
        return product

    def delete_product(self, product_id: str) -> Optional[Product]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
            if not row:
                return None
            product = self._row_to_product(row)
            conn.execute("DELETE FROM cart_items WHERE product_id = ?", (product_id,))
            conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
            return product

    # --- Cart ---
    def get_cart(self, session_id: str) -> CartSummary:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.quantity, p.*
                FROM cart_items c
                JOIN products p ON p.id = c.product_id
                WHERE c.session_id = ?
                ORDER BY c.updated_at ASC
                """,
                (session_id,),
            ).fetchall()
            items: list[CartItem] = []
            subtotal = 0.0
            total_qty = 0
            for r in rows:
                prod = self._row_to_product(r)
                qty = int(r["quantity"])
                line_total = round(prod.price * qty, 2)
                subtotal += line_total
                total_qty += qty
                items.append(CartItem(product=prod, quantity=qty, line_total=line_total))
            tax = 0.0
            shipping = 0.0
            return CartSummary(
                session_id=session_id,
                items=items,
                subtotal=round(subtotal, 2),
                tax=tax,
                shipping=shipping,
                total=round(subtotal + tax + shipping, 2),
                item_count=total_qty,
            )

    def add_to_cart(self, session_id: str, product_id: str, quantity: int = 1) -> CartSummary:
        if quantity < 1:
            raise ValueError("Quantity must be at least 1.")
        with self._connect() as conn:
            prod_row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
            if not prod_row:
                raise ValueError("Product not found.")
            stock = int(prod_row["stock"])
            existing = conn.execute(
                "SELECT quantity FROM cart_items WHERE session_id = ? AND product_id = ?",
                (session_id, product_id),
            ).fetchone()
            new_qty = (int(existing["quantity"]) if existing else 0) + quantity
            if new_qty > stock:
                raise ValueError(f"Only {stock} units of {prod_row['name']} are in stock.")
            conn.execute(
                """
                INSERT INTO cart_items (session_id, product_id, quantity, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(session_id, product_id) DO UPDATE SET
                    quantity = excluded.quantity,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (session_id, product_id, new_qty),
            )
        return self.get_cart(session_id)

    def update_cart_quantity(self, session_id: str, product_id: str, quantity: int) -> CartSummary:
        with self._connect() as conn:
            if quantity <= 0:
                conn.execute(
                    "DELETE FROM cart_items WHERE session_id = ? AND product_id = ?",
                    (session_id, product_id),
                )
            else:
                prod_row = conn.execute("SELECT name, stock FROM products WHERE id = ?", (product_id,)).fetchone()
                if not prod_row:
                    raise ValueError("Product not found.")
                stock = int(prod_row["stock"])
                if quantity > stock:
                    raise ValueError(f"Only {stock} units of {prod_row['name']} are in stock.")
                cur = conn.execute(
                    """
                    UPDATE cart_items SET quantity = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE session_id = ? AND product_id = ?
                    """,
                    (quantity, session_id, product_id),
                )
                if cur.rowcount == 0:
                    raise ValueError("Item is not in your cart.")
        return self.get_cart(session_id)

    def remove_from_cart(self, session_id: str, product_id: str) -> CartSummary:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM cart_items WHERE session_id = ? AND product_id = ?",
                (session_id, product_id),
            )
        return self.get_cart(session_id)

    # --- Orders ---
    def create_order(
        self, session_id: str, delivery_info: DeliveryInfo, payment_method: str
    ) -> OrderRecord:
        issue = delivery_field_issue(delivery_info)
        if issue:
            raise ValueError(f"Valid {issue.replace('_', ' ')} is required before placing an order.")

        address_str = (
            f"{delivery_info.address}, {delivery_info.city}, "
            f"{delivery_info.state} - {delivery_info.pin_code}"
        )

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cart = self.get_cart(session_id)
            if not cart.items:
                raise ValueError("Your cart is empty.")

            for item in cart.items:
                row = conn.execute("SELECT stock, name FROM products WHERE id = ?", (item.product.id,)).fetchone()
                if not row or int(row["stock"]) < item.quantity:
                    raise ValueError(f"Insufficient stock for {item.product.name}.")
                conn.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ?",
                    (item.quantity, item.product.id),
                )

            order_id = f"VC-{uuid.uuid4().hex[:12].upper()}"
            items_payload = json.dumps([i.model_dump() for i in cart.items])
            conn.execute(
                """
                INSERT INTO orders (order_id, session_id, customer_name, phone, delivery_address, delivery_info_json, items_json, subtotal, total, payment_method, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Simulated Order Placed')
                """,
                (
                    order_id,
                    session_id,
                    delivery_info.full_name,
                    delivery_info.mobile,
                    address_str,
                    json.dumps(delivery_info.model_dump()),
                    items_payload,
                    cart.subtotal,
                    cart.total,
                    payment_method,
                ),
            )
            conn.execute("DELETE FROM cart_items WHERE session_id = ?", (session_id,))

            created_row = conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id,)).fetchone()
            return self._row_to_order(created_row)

    @staticmethod
    def _row_to_order(row: sqlite3.Row) -> OrderRecord:
        raw_items = json.loads(row["items_json"])
        items = [CartItem(**i) for i in raw_items]
        delivery_payload = row["delivery_info_json"] if "delivery_info_json" in row.keys() else None
        delivery_info = (
            DeliveryInfo(**json.loads(delivery_payload))
            if delivery_payload
            else DeliveryInfo(
                full_name=row["customer_name"],
                mobile=row["phone"],
                address=row["delivery_address"],
            )
        )
        return OrderRecord(
            order_id=row["order_id"],
            session_id=row["session_id"],
            customer_name=row["customer_name"],
            phone=row["phone"],
            delivery_address=row["delivery_address"],
            delivery_info=delivery_info,
            items=items,
            subtotal=float(row["subtotal"]),
            total=float(row["total"]),
            payment_method=row["payment_method"] if "payment_method" in row.keys() else "Not recorded",
            status=row["status"],
            created_at=str(row["created_at"]),
        )

    def get_orders(self, session_id: str) -> list[OrderRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM orders WHERE session_id = ? ORDER BY created_at DESC, rowid DESC",
                (session_id,),
            ).fetchall()
            return [self._row_to_order(r) for r in rows]

    def get_order_by_id(self, order_id: str) -> Optional[OrderRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM orders WHERE UPPER(order_id) = UPPER(?)",
                (order_id.strip(),),
            ).fetchone()
            return self._row_to_order(row) if row else None
