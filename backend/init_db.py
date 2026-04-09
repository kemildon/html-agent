from backend.database import SessionLocal, engine
from backend import models

def init_db():
    models.Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    
    # Check if we already have trades
    if db.query(models.Trade).count() == 0:
        mock_trades = [
            models.Trade(symbol="AAPL", quantity=100, price=180.50, side="BUY", user_id="user_1"),
            models.Trade(symbol="TSLA", quantity=50, price=240.20, side="SELL", user_id="user_1"),
            models.Trade(symbol="MSFT", quantity=200, price=370.10, side="BUY", user_id="user_1"),
            models.Trade(symbol="NVDA", quantity=500, price=850.00, side="BUY", user_id="user_1"),
            models.Trade(symbol="AMZN", quantity=150, price=175.00, side="SELL", user_id="user_1"),
        ]
        db.add_all(mock_trades)
        db.commit()
        print("Database initialized with mock trades.")
    else:
        print("Database already contains data.")
    
    db.close()

if __name__ == "__main__":
    init_db()
