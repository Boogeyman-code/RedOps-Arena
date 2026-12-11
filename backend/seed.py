from backend.database import SessionLocal, engine, Base
from backend.models.lab import Lab

Base.metadata.create_all(bind=engine)

LABS = [
    {
        "slug": "sql-injection-basics",
        "title": "SQL Injection Basics",
        "description": "Learn to identify and exploit SQL injection vulnerabilities in a login form.",
        "category": "Web VAPT",
        "difficulty": "beginner",
        "status": "published"
    },
    {
        "slug": "xss-reflected",
        "title": "Reflected XSS",
        "description": "Discover and exploit reflected cross-site scripting vulnerabilities.",
        "category": "Web VAPT",
        "difficulty": "beginner",
        "status": "published"
    },
    {
        "slug": "idor-lab",
        "title": "Insecure Direct Object Reference",
        "description": "Exploit IDOR vulnerabilities to access unauthorized resources.",
        "category": "Web VAPT",
        "difficulty": "intermediate",
        "status": "published"
    },
]

db = SessionLocal()

for lab_data in LABS:
    exists = db.query(Lab).filter(Lab.slug == lab_data["slug"]).first()
    if not exists:
        db.add(Lab(**lab_data))

db.commit()
db.close()

print("Labs seeded successfully.")
