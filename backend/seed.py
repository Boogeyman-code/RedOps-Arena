from backend.database import SessionLocal
from backend.lab_engine.services.lab_service import import_phase5_catalog


with SessionLocal() as db:
    releases = import_phase5_catalog(db)

print(f"Imported or reconciled {len(releases)} lab draft releases.")
