from fastapi import FastAPI, HTTPException


app = FastAPI(title="RedOps IDOR Lab")
users = {
    1: {"id": 1, "name": "Alice", "role": "customer", "email": "alice@example.com"},
    2: {"id": 2, "name": "Bob", "role": "customer", "email": "bob@example.com"},
    3: {"id": 3, "name": "Admin", "role": "administrator", "email": "admin@example.com"},
}
orders = {
    101: {"id": 101, "owner_id": 1, "product": "Laptop", "total": 1200},
    102: {"id": 102, "owner_id": 2, "product": "Keyboard", "total": 85},
    103: {"id": 103, "owner_id": 3, "product": "Router", "total": 300},
}


@app.get("/health")
def health() -> dict:
    return {"status": "healthy"}


@app.get("/api/users/{user_id}")
def get_user(user_id: int) -> dict:
    if user_id not in users:
        raise HTTPException(status_code=404, detail="User not found")
    return users[user_id]


@app.get("/api/orders/{order_id}")
def get_order(order_id: int) -> dict:
    if order_id not in orders:
        raise HTTPException(status_code=404, detail="Order not found")
    return orders[order_id]
