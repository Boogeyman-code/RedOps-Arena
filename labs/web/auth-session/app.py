from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel


app = FastAPI(title="RedOps Authentication Lab")
users = {
    "alice": {"password": "password", "role": "customer"},
    "admin": {"password": "admin", "role": "administrator"},
}
active_sessions: dict[str, str] = {}
reset_codes: dict[str, str] = {}


class LoginRequest(BaseModel):
    username: str
    password: str


class ResetRequest(BaseModel):
    username: str


class ResetConfirm(BaseModel):
    username: str
    code: str
    new_password: str


@app.get("/health")
def health() -> dict:
    return {"status": "healthy"}


@app.post("/login")
def login(body: LoginRequest) -> JSONResponse:
    user = users.get(body.username)
    if user is None or user["password"] != body.password:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    session_id = f"{body.username}-session"
    active_sessions[session_id] = body.username
    response = JSONResponse({"session_id": session_id, "role": user["role"]})
    response.set_cookie("lab_session", session_id)
    return response


@app.post("/reset/request")
def request_reset(body: ResetRequest) -> dict:
    if body.username not in users:
        raise HTTPException(status_code=404, detail="User not found")
    reset_codes[body.username] = "123456"
    return {"code": "123456"}


@app.post("/reset/confirm")
def confirm_reset(body: ResetConfirm) -> dict:
    if reset_codes.get(body.username) != body.code:
        raise HTTPException(status_code=400, detail="Invalid reset code")
    users[body.username]["password"] = body.new_password
    return {"status": "password_reset"}
