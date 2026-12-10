"""Single-process paper state storage; durable only on a persistent volume."""
import json
import os
import tempfile
from pathlib import Path
from demo_engine import DemoEngine

def engine_data(engine):
    return dict(cash=engine.ledger.cash, spent=engine.ledger.spent, entries=engine.ledger.entries, reservations=engine.ledger.reservations, reservation_events=engine.ledger.reservation_events, execution_ids=sorted(engine.ledger.execution_ids),
                equity_samples=engine.equity_samples, session_id=engine.session_id, position=engine.position, history=engine.history, service_config=engine.service_config, traded=sorted(engine.traded))


def save(engine, path):
    save_json(engine_data(engine), path)


def save_json(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(data,f,allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def load(path):
    path=Path(path)
    if not path.exists():
        return DemoEngine()
    data=json.loads(path.read_text())
    return restore(data)


def restore(data):
    engine = DemoEngine()
    for key in ("cash","spent"):
        if type(data[key]) is not int or data[key]<0:
            raise ValueError("Invalid saved ledger")
        setattr(engine.ledger,key,data[key])
    engine.ledger.entries=data["entries"]
    engine.ledger.reservations=data.get("reservations", {})
    engine.ledger.reservation_events=data.get("reservation_events", [])
    engine.ledger.execution_ids=set(data.get("execution_ids", []))
    engine.position=data["position"]
    engine.equity_samples = data.get("equity_samples", [])
    engine.session_id = data.get("session_id", "initial")
    engine.service_config = data.get("service_config")
    engine.history=data["history"]
    engine.traded=set(data["traded"])
    return engine
