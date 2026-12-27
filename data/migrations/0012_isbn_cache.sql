-- Migration 0012: Move isbn_cache table DDL into schema migrations
CREATE TABLE IF NOT EXISTS isbn_cache (
    isbn TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    author TEXT,
    publisher TEXT,
    published_year TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
