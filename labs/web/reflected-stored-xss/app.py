from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse


app = FastAPI(title="RedOps XSS Lab")
comments: list[str] = []


@app.get("/health")
def health() -> dict:
    return {"status": "healthy"}


@app.get("/search")
def reflected_search(q: str = "") -> HTMLResponse:
    return HTMLResponse(
        "<html><body><h1>Search</h1>"
        f"<p>You searched for: {q}</p>"
        f"<form><input name='q' value='{q}'></form></body></html>"
    )


@app.get("/comments")
def list_comments() -> HTMLResponse:
    rendered = "".join(f"<li>{comment}</li>" for comment in comments)
    return HTMLResponse(
        "<html><body><h1>Comments</h1>"
        f"<ul>{rendered}</ul>"
        "<form method='post' action='/comments'><input name='comment'></form>"
        "</body></html>"
    )


@app.post("/comments")
def add_comment(comment: str = Form(...)) -> HTMLResponse:
    comments.append(comment)
    return list_comments()
