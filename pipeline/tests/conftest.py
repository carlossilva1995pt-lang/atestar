import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import collector  # noqa: E402
import common  # noqa: E402


@pytest.fixture
def conn(tmp_path):
    connection = common.connect(tmp_path / "test.db")
    yield connection
    connection.close()


def row(station_id=1, price="1,600 €", updated="2026-12-10 08:00", **extra):
    """A PesquisarPostos row, shaped like the real ones in samples/."""
    return {"Id": station_id, "Nome": f"Posto {station_id}", "TipoPosto": "Outro",
            "Municipio": "Almada", "Preco": price, "Marca": "GALP",
            "Combustivel": "Gasóleo simples", "DataAtualizacao": updated,
            "Distrito": "Setúbal", "Morada": "Rua A", "Localidade": "Almada",
            "CodPostal": "2800-001", "Latitude": 38.68, "Longitude": -9.16,
            "Quantidade": 1, **extra}


def fuel(*rows, id=2101, complete=True):
    return collector.FuelFetch(id, f"Fuel {id}", "litro", list(rows), complete)


def ingest(conn, seen_at, *rows, **kwargs):
    return collector.store(conn, [fuel(*rows, **kwargs)], seen_at)


def changes(conn, station_id=1):
    return [tuple(r) for r in conn.execute(
        "SELECT price, valid_from FROM price_changes WHERE station_id = ? "
        "ORDER BY fuel, valid_from", (station_id,))]
