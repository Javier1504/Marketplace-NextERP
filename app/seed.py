#initial master data

from sqlalchemy.orm import Session
from .models import User
from .auth import hash_password

def seed_admin(db: Session):
    # admin
    admin = db.query(User).filter(User.username == "admin").first()
    if not admin:
        admin = User(username="admin", password_hash=hash_password("admin123"), role="admin")
        db.add(admin)

    # buyer demo
    buyer = db.query(User).filter(User.username == "buyer").first()
    if not buyer:
        buyer = User(username="buyer", password_hash=hash_password("buyer123"), role="buyer")
        db.add(buyer)

    db.commit()
