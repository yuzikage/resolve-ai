import pytest

from backend import config, db


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    db.initialize()
    return db


@pytest.fixture
def sample_txn(database):
    with database.connect(write=True) as conn:
        conn.execute("""
            INSERT INTO transactions(id, user_id, bank_id, merchant_id, amount_inr, type,
             age_days, bank_script_json, merchant_status, scenario_id)
            VALUES ('test', 'u1', 'bank-a', 'shop', 300, 'P2M', 0, '[]', 'UNPAID', 'test')
        """)
        return database.transaction(conn, "test")
