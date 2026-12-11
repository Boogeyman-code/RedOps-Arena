import sqlite3
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse


app = FastAPI(title="RedOps SQL Injection Lab")


def database() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL
        );
        INSERT INTO products VALUES
            (1, 'Laptop', 'Portable workstation'),
            (2, 'Keyboard', 'Mechanical keyboard'),
            (3, 'Router', 'Office network router');
        """
    )
    return connection


@app.on_event("startup")
def startup() -> None:
    app.state.database = database()


@app.get("/health")
def health() -> dict:
    return {"status": "healthy"}


@app.get("/products")
def search_products(search: str = Query(default="")) -> HTMLResponse:
    query = (
        "SELECT id, name, description FROM products "
        f"WHERE name LIKE '%{search}%' OR description LIKE '%{search}%'"
    )
    try:
        rows = app.state.database.execute(query).fetchall()
    except sqlite3.DatabaseError as error:
        return HTMLResponse(
            f"<html><body><h1>Database error</h1><pre>{error}</pre></body></html>",
            status_code=500,
        )
    items = "".join(
        f"<li>{row['id']} - {row['name']}: {row['description']}</li>"
        for row in rows
    )
    return HTMLResponse(
        "<html><body><h1>Product Search</h1>"
        f"<form><input name='search' value='{search}'></form>"
        f"<ul>{items}</ul></body></html>"
    )
