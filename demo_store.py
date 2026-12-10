"""Single-process paper state storage; durable only on a persistent volume."""
import json
import os
import tempfile
from pathlib import Path
from demo_engine import DemoEngine

def engine_data(engine):
    return dict(cash=engine.ledger.cash, spent=engine.ledger.spent, entries=engine.ledger.entries,
                position=engine.position, history=engine.history, traded=sorted(engine.traded))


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
    engine.position=data["position"]
    engine.history=data["history"]
    engine.traded=set(data["traded"])
    return engine
