import os
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from typing import List
from datetime import datetime

from .db import Base, engine, get_db
from .models import User, Item, StockMove, SalesOrder, SalesOrderLine, Invoice
from .schemas import (
    TokenOut, RegisterBuyerIn, MeOut,
    ItemIn, ItemOut, StockInIn,
    SOCreateIn, SOOut,
)
from .auth import verify_password, hash_password, create_access_token, get_current_user, require_role
from .seed import seed_admin

app = FastAPI(title="NextERP Lite")
Base.metadata.create_all(bind=engine)

@app.on_event("startup")
def _startup():
    from .db import SessionLocal
    db = SessionLocal()
    try:
        seed_admin(db)
    finally:
        db.close()

# ---------------- UI helpers ----------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.join(BASE_DIR, "ui")

def _ui_file(name: str) -> str:
    p = os.path.join(UI_DIR, name)
    if not os.path.exists(p):
        raise HTTPException(status_code=500, detail=f"UI file not found: {p}")
    return p

@app.get("/")
def root():
    return RedirectResponse(url="/ui/login")

@app.get("/health")
def health():
    return {"ok": True, "docs": "/docs", "ui_login": "/ui/login"}

# UI ROUTES (PUBLIC)
@app.get("/ui/login")
def ui_login():
    return FileResponse(_ui_file("index.html"))

@app.get("/ui/register")
def ui_register():
    return FileResponse(_ui_file("register.html"))

@app.get("/ui/admin")
def ui_admin():
    return FileResponse(_ui_file("admin.html"))

@app.get("/ui/buyer")
def ui_buyer():
    return FileResponse(_ui_file("buyer.html"))

# ---------------- AUTH ----------------
@app.post("/auth/login", response_model=TokenOut)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_access_token({"sub": user.username, "role": user.role})
    return TokenOut(access_token=token)

@app.get("/auth/me", response_model=MeOut)
def me(me: User = Depends(get_current_user)):
    return MeOut(id=me.id, username=me.username, role=me.role)

@app.post("/auth/register-buyer")
def register_buyer(payload: RegisterBuyerIn, db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == payload.username).first():
        raise HTTPException(status_code=400, detail="Username already exists")
    u = User(username=payload.username, password_hash=hash_password(payload.password), role="buyer")
    db.add(u); db.commit(); db.refresh(u)
    return {"ok": True, "id": u.id, "username": u.username, "role": u.role}

# ---------------- ITEMS (admin create, everyone view) ----------------
@app.post("/items", response_model=ItemOut)
def create_item(payload: ItemIn, db: Session = Depends(get_db), _=Depends(require_role("admin"))):
    if db.query(Item).filter(Item.sku == payload.sku).first():
        raise HTTPException(status_code=400, detail="SKU already exists")
    it = Item(sku=payload.sku, name=payload.name, price=payload.price)
    db.add(it); db.commit(); db.refresh(it)
    return it

@app.get("/items", response_model=List[ItemOut])
def list_items(db: Session = Depends(get_db), _=Depends(get_current_user)):
    return db.query(Item).order_by(Item.id.desc()).all()

# ---------------- STOCK (admin add stock) ----------------
@app.post("/stock/in")
def stock_in(payload: StockInIn, db: Session = Depends(get_db), _=Depends(require_role("admin"))):
    it = db.query(Item).get(payload.item_id)
    if not it:
        raise HTTPException(status_code=404, detail="Item not found")
    mv = StockMove(item_id=payload.item_id, qty_in=payload.qty, qty_out=0)
    db.add(mv); db.commit()
    return {"ok": True, "item_id": payload.item_id, "qty_in": payload.qty}

@app.get("/reports/stock")
def report_stock(db: Session = Depends(get_db), _=Depends(get_current_user)):
    items = db.query(Item).all()
    out = []
    for it in items:
        ins = db.query(StockMove.qty_in).filter(StockMove.item_id == it.id).all()
        outs = db.query(StockMove.qty_out).filter(StockMove.item_id == it.id).all()
        total_in = sum(x[0] for x in ins) if ins else 0
        total_out = sum(x[0] for x in outs) if outs else 0
        out.append({"item_id": it.id, "sku": it.sku, "name": it.name, "stock_on_hand": total_in - total_out})
    return out

# ---------------- SALES ORDER ----------------
def _stock_on_hand(db: Session, item_id: int) -> int:
    ins = db.query(StockMove.qty_in).filter(StockMove.item_id == item_id).all()
    outs = db.query(StockMove.qty_out).filter(StockMove.item_id == item_id).all()
    total_in = sum(x[0] for x in ins) if ins else 0
    total_out = sum(x[0] for x in outs) if outs else 0
    return total_in - total_out

@app.post("/sales-orders", response_model=SOOut)
def create_so(payload: SOCreateIn, db: Session = Depends(get_db), me: User = Depends(get_current_user)):
    if me.role != "buyer":
        raise HTTPException(status_code=403, detail="Buyer only")

    if not payload.lines:
        raise HTTPException(status_code=400, detail="Cart empty")

    so = SalesOrder(buyer_user_id=me.id, status="DRAFT")
    db.add(so); db.flush()

    for ln in payload.lines:
        it = db.query(Item).get(ln.item_id)
        if not it:
            raise HTTPException(status_code=404, detail=f"Item {ln.item_id} not found")
        db.add(SalesOrderLine(order_id=so.id, item_id=it.id, qty=ln.qty, unit_price=it.price))

    db.commit(); db.refresh(so)
    return so

@app.get("/me/sales-orders", response_model=List[SOOut])
def my_orders(db: Session = Depends(get_db), me: User = Depends(get_current_user)):
    if me.role != "buyer":
        raise HTTPException(status_code=403, detail="Buyer only")
    return db.query(SalesOrder).filter(SalesOrder.buyer_user_id == me.id).order_by(SalesOrder.id.desc()).all()

@app.get("/admin/sales-orders", response_model=List[SOOut])
def admin_orders(db: Session = Depends(get_db), _=Depends(require_role("admin"))):
    return db.query(SalesOrder).order_by(SalesOrder.id.desc()).all()

@app.post("/admin/sales-orders/{so_id}/confirm", response_model=SOOut)
def admin_confirm(so_id: int, db: Session = Depends(get_db), _=Depends(require_role("admin"))):
    so = db.query(SalesOrder).get(so_id)
    if not so:
        raise HTTPException(status_code=404, detail="SO not found")
    if so.status != "DRAFT":
        raise HTTPException(status_code=400, detail=f"Invalid status: {so.status}")

    # cek status barang avail/unavail
    for ln in so.lines:
        if _stock_on_hand(db, ln.item_id) < ln.qty:
            raise HTTPException(status_code=400, detail=f"Stock not enough for item_id={ln.item_id}")

    so.status = "CONFIRMED"
    db.commit(); db.refresh(so)
    return so

@app.post("/sales-orders/{so_id}/pay", response_model=SOOut)
def buyer_pay(so_id: int, db: Session = Depends(get_db), me: User = Depends(get_current_user)):
    # buyer bayar, lalu langsung generate invoice + kurangi stok
    so = db.query(SalesOrder).get(so_id)
    if not so:
        raise HTTPException(status_code=404, detail="SO not found")
    if me.role != "buyer" or so.buyer_user_id != me.id:
        raise HTTPException(status_code=403, detail="Forbidden")
    if so.status != "CONFIRMED":
        raise HTTPException(status_code=400, detail=f"Order must be CONFIRMED before PAY. Current={so.status}")
    if so.invoice is not None:
        return so  # sudah pernah invoiced

    # kurangi stok (qty_out)
    for ln in so.lines:
        db.add(StockMove(item_id=ln.item_id, qty_in=0, qty_out=ln.qty))

    total = sum(ln.qty * ln.unit_price for ln in so.lines)
    inv_no = f"INV-{so.id:06d}-{datetime.utcnow().strftime('%Y%m%d')}"
    inv = Invoice(order_id=so.id, invoice_no=inv_no, total=total)
    db.add(inv)
    so.status = "INVOICED"  # atau "PAID" lalu "INVOICED"; biar simpel langsung INVOICED
    db.commit(); db.refresh(so)
    return so

@app.get("/sales-orders/{so_id}", response_model=SOOut)
def get_so(so_id: int, db: Session = Depends(get_db), me: User = Depends(get_current_user)):
    so = db.query(SalesOrder).get(so_id)
    if not so:
        raise HTTPException(status_code=404, detail="SO not found")
    if me.role == "buyer" and so.buyer_user_id != me.id:
        raise HTTPException(status_code=403, detail="Forbidden")
    return so
